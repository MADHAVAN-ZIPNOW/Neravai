import os
import shutil
import time
from typing import Dict, Iterable, List, Set, Tuple

from app.core.config import settings
from app.core.fsutil import DATA_FOLDERS, data_dir
from app.core.queueing import publish_job
from app.core.redis_client import get_redis, list_workers
from app.db.connection import db
from app.db.jobs_repo import TERMINAL_STATUSES, add_event, audit, stale_open_jobs
from app.db.overview_repo import busy_document_ids, finished_empty_document_ids
from app.services import quality_audit
from app.services.image_hold import held_paths_ever
from app.services.job_actions import ActionError, reprocess_document

STALE_MINUTES = 10  # an unfinished job untouched this long is parked, not running
BATCH_DEFAULT = 25
BATCH_MAX = 5000  # the admin picks the size in the dashboard; this only stops a runaway request
MAX_UNFINISHED_JOBS = 5000  # refuse to pile more work on while this much is still unfinished
SKIP_NAMES = {"desktop.ini", "thumbs.db"}
SKIP_SUFFIXES = (".exe", ".ini", ".part")  # shortcuts (.lnk) are loaded: the pipeline records what they point to
CACHE_SECONDS = 30
# Bump this when extraction or cleaning gets better: every flagged document is then re-run once more.
QUALITY_VERSION = "2026-11-quality-1"
RERUN_KEY = f"pipeline:rerun:{QUALITY_VERSION}"
_cache: Dict[str, Tuple[float, dict]] = {}
SOURCE_CACHE_SECONDS = 300
_source_cache: Dict[str, Tuple[float, Set[str]]] = {}


def source_files() -> List[str]:
    """Relative paths of the unprocessed case files, minus shortcuts, executables and system files."""
    root = settings.source_root
    found = []
    for folder, _dirs, names in os.walk(root):
        for name in names:
            lowered = name.lower()
            if name.startswith(("~$", ".")) or lowered in SKIP_NAMES or lowered.endswith(SKIP_SUFFIXES):
                continue
            found.append(os.path.relpath(os.path.join(folder, name), root).replace("\\", "/"))
    return sorted(found)


def files_in_pipeline() -> Set[str]:
    """Relative paths of every file already in the pipeline's data folders (it moves each file along them).

    Walked once per call: a stat per source file is far too slow across the Docker mount.
    """
    found: Set[str] = held_paths_ever()  # held images count even after the person deletes them from the folder
    for folder in DATA_FOLDERS:
        root = data_dir(folder)
        for current, dirs, names in os.walk(root):
            dirs[:] = [name for name in dirs if name != ".work"]
            found.update(os.path.relpath(os.path.join(current, name), root).replace("\\", "/") for name in names)
    return found


def source_file_set() -> Set[str]:
    """The source files as a set, remembered for a few minutes (listing the folder takes seconds)."""
    cached = _source_cache.get("files")
    if cached and time.monotonic() - cached[0] < SOURCE_CACHE_SECONDS:
        return cached[1]
    files = set(source_files()) if os.path.isdir(settings.source_root) else set()
    _source_cache["files"] = (time.monotonic(), files)
    return files


def not_yet_loaded() -> List[str]:
    taken = files_in_pipeline()
    return [rel for rel in source_files() if rel not in taken]


def unfinished_job_count(conn) -> int:
    row = conn.execute(
        "SELECT count(*) AS n FROM ingestion_jobs WHERE NOT (status = ANY(%s))", (list(TERMINAL_STATUSES),)
    ).fetchone()
    return row["n"]


def backlog() -> dict:
    """Counts for the dashboard card. Cached briefly because listing the folders takes a few seconds."""
    cached = _cache.get("backlog")
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    value = compute_backlog()
    _cache["backlog"] = (time.monotonic(), value)
    return value


def without_working_jobs(jobs: List[dict], working_ids: Set[int]) -> List[dict]:
    """Drop the jobs a worker is holding right now: they are running, so they are not stuck."""
    return [job for job in jobs if job["id"] not in working_ids]


def working_job_ids() -> Set[int]:
    """Job ids that a worker's heartbeat says it is busy with at this moment."""
    return {w["job_id"] for w in list_workers() if w.get("status") == "busy" and w.get("job_id")}


def parked_jobs(conn) -> List[dict]:
    return without_working_jobs(stale_open_jobs(conn, STALE_MINUTES), working_job_ids())


def pick_documents_to_rerun(flagged: Iterable[int], already_done: Set[int], busy: Set[int]) -> List[int]:
    """Flagged documents that were not yet re-run under this quality version and are not being worked on now."""
    return sorted(set(flagged) - already_done - busy)


def documents_to_rerun(conn) -> List[int]:
    """Documents whose stored text is unreadable, or that finished with nothing searchable (photos excluded)."""
    flagged = set(quality_audit.audit()["unreadable_document_ids"]) | set(finished_empty_document_ids(conn))
    done = {int(item) for item in get_redis().smembers(RERUN_KEY)}
    return pick_documents_to_rerun(flagged, done, busy_document_ids(conn, list(TERMINAL_STATUSES)))


def compute_backlog() -> dict:
    available = os.path.isdir(settings.source_root)
    files = source_files() if available else []
    taken = files_in_pipeline()
    remaining = [rel for rel in files if rel not in taken]
    with db() as conn:
        parked = parked_jobs(conn)
        unfinished = unfinished_job_count(conn)
        rerun = documents_to_rerun(conn)
    return {
        "source_available": available,
        "source_total": len(files),
        "remaining": len(remaining),
        "unfinished_jobs": unfinished,
        "parked_jobs": len(parked),
        "parked_files": [job["file_name"] for job in parked[:5]],
        "rerun_documents": len(rerun),
        "batch_size": BATCH_DEFAULT,
    }


def reprocess_flagged(actor: str) -> int:
    """Re-run each flagged document through the current pipeline, once per quality version."""
    with db() as conn:
        document_ids = documents_to_rerun(conn)
    for document_id in document_ids:
        reprocess_document(document_id, actor)
        get_redis().sadd(RERUN_KEY, document_id)
    _cache.clear()
    return len(document_ids)


def resume_parked(actor: str) -> int:
    """Put every parked (unfinished, untouched) job back on the queue; each continues from its own stage."""
    with db() as conn:
        parked = parked_jobs(conn)
        for job in parked:
            add_event(conn, job["id"], job["current_stage"] or "QUEUED", "RETRY", f"resumed by {actor}")
        audit(conn, actor, "pipeline_resume", "pipeline", {"job_ids": [job["id"] for job in parked]})
    for job in parked:
        publish_job(job["id"])
    _cache.clear()
    return len(parked)


def copy_to_incoming(rel_path: str) -> None:
    target = os.path.join(data_dir("incoming"), rel_path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(os.path.join(settings.source_root, rel_path), target + ".part")
    os.replace(target + ".part", target)  # the watcher ignores .part, so it never reads a half-copied file


def load_batch(count: int, actor: str) -> dict:
    """Copy the next unprocessed case files into incoming/; the watcher then runs them through the pipeline."""
    if not os.path.isdir(settings.source_root):
        raise ActionError("the source folder is not mounted (set SOURCE_DIR in .env)", 503)
    with db() as conn:
        unfinished = unfinished_job_count(conn)
    if unfinished >= MAX_UNFINISHED_JOBS:
        raise ActionError(f"{unfinished} jobs are still unfinished; let the pipeline catch up first", 409)
    batch = not_yet_loaded()[: max(1, min(count, BATCH_MAX))]
    copied, failed = [], []
    for rel_path in batch:
        try:
            copy_to_incoming(rel_path)
            copied.append(rel_path)
        except OSError:
            failed.append(rel_path)
    with db() as conn:
        audit(conn, actor, "pipeline_load_batch", "pipeline", {"copied": len(copied), "failed": failed[:20]})
    _cache.clear()
    return {"copied": len(copied), "failed": len(failed), "remaining": len(not_yet_loaded())}


def run_pipeline(actor: str, batch_size: int = BATCH_DEFAULT) -> dict:
    """The one Run button: resume stuck jobs, re-run flagged documents, then load `batch_size` more files."""
    result = {"resumed": resume_parked(actor), "rerun": reprocess_flagged(actor),
              "copied": 0, "failed": 0, "remaining": None, "note": None}
    try:
        loaded = load_batch(batch_size, actor)
        result.update(copied=loaded["copied"], failed=loaded["failed"], remaining=loaded["remaining"])
    except ActionError as error:  # e.g. still busy: the first two steps already ran, so say why files were not loaded
        result["note"] = str(error)
    with db() as conn:
        audit(conn, actor, "pipeline_run", "pipeline", {k: result[k] for k in ("resumed", "rerun", "copied")})
    _cache.clear()
    return result
