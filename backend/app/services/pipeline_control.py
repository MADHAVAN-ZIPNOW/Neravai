import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, List, Optional, Set, Tuple

from app.core.config import settings
from app.core.fsutil import DATA_FOLDERS, data_dir
from app.core.queueing import publish_job
from redis.exceptions import RedisError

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
CACHE_SECONDS = 60
_refresh_lock = threading.Lock()  # only one background refresh of the backlog at a time
# Bump this when extraction or cleaning gets better: every flagged document is then re-run once more.
QUALITY_VERSION = "2026-11-quality-1"
RERUN_KEY = f"pipeline:rerun:{QUALITY_VERSION}"
_cache: Dict[str, Tuple[float, dict]] = {}
SOURCE_CACHE_SECONDS = 300
_source_cache: Dict[str, Tuple[float, Set[str]]] = {}
COPY_WORKERS = 8  # the Windows share answers about one file per second per request, so copy several at once
_loader = {"running": False, "total": 0, "copied": 0, "failed": 0}  # progress of the background copy
_loader_lock = threading.Lock()
_loader_thread: Optional[threading.Thread] = None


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


SET_ASIDE_FOLDERS = re.compile(r"^_(duplicates|shortcuts|photo_only|excluded)/")  # inside data/processed


def original_path(rel_path: str) -> str:
    """A file the pipeline set aside (a duplicate, a shortcut...) sits under processed/_duplicates/<original path>.
    It is still a loaded file, so it must count as loaded under its original path."""
    return SET_ASIDE_FOLDERS.sub("", rel_path)


def files_in_pipeline() -> Set[str]:
    """Relative paths of every file already in the pipeline's data folders (it moves each file along them).

    Walked once per call: a stat per source file is far too slow across the Docker mount.
    """
    found: Set[str] = set()
    if _queue["ok"]:
        try:
            found = held_paths_ever()  # held images count even after the person deletes them from the folder
        except RedisError:  # queue down: the folders below are still counted
            found = set()
    for folder in DATA_FOLDERS:
        root = data_dir(folder)
        for current, dirs, names in os.walk(root):
            dirs[:] = [name for name in dirs if name != ".work"]
            found.update(original_path(os.path.relpath(os.path.join(current, name), root).replace("\\", "/"))
                         for name in names)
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


def refresh_backlog() -> None:
    try:
        _cache["backlog"] = (time.monotonic(), compute_backlog())
    finally:
        _refresh_lock.release()


def backlog() -> dict:
    """Counts for the dashboard card. Listing the folders takes 5-10 s across the Windows share, so a page that is
    open never waits for it: an old answer is returned at once and a fresh one is computed in the background."""
    cached = _cache.get("backlog")
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    if cached:
        if _refresh_lock.acquire(blocking=False):  # one refresh at a time, however many tabs ask
            threading.Thread(target=refresh_backlog, daemon=True).start()
        return cached[1]
    value = compute_backlog()  # the very first call has nothing to show yet
    _cache["backlog"] = (time.monotonic(), value)
    return value


def without_working_jobs(jobs: List[dict], working_ids: Set[int]) -> List[dict]:
    """Drop the jobs a worker is holding right now: they are running, so they are not stuck."""
    return [job for job in jobs if job["id"] not in working_ids]


_queue = {"ok": True}  # the last answer of queue_reachable(), set at the start of each backlog refresh


def queue_reachable() -> bool:
    """Whether the job queue (Redis) answers. The dashboard shows the counts it can either way."""
    try:
        return bool(get_redis().ping())
    except RedisError:
        return False


def working_job_ids() -> Set[int]:
    """Job ids that a worker's heartbeat says it is busy with at this moment (none known when the queue is down)."""
    if not _queue["ok"]:
        return set()
    try:
        return {w["job_id"] for w in list_workers() if w.get("status") == "busy" and w.get("job_id")}
    except RedisError:
        return set()


def parked_jobs(conn) -> List[dict]:
    return without_working_jobs(stale_open_jobs(conn, STALE_MINUTES), working_job_ids())


def pick_documents_to_rerun(flagged: Iterable[int], already_done: Set[int], busy: Set[int]) -> List[int]:
    """Flagged documents that were not yet re-run under this quality version and are not being worked on now."""
    return sorted(set(flagged) - already_done - busy)


def documents_to_rerun(conn) -> List[int]:
    """Documents whose stored text is unreadable, or that finished with nothing searchable (photos excluded)."""
    flagged = set(quality_audit.audit()["unreadable_document_ids"]) | set(finished_empty_document_ids(conn))
    done: Set[int] = set()
    if _queue["ok"]:
        try:
            done = {int(item) for item in get_redis().smembers(RERUN_KEY)}
        except RedisError:  # queue down: nothing can be re-run now anyway, so report none as done
            done = set()
    return pick_documents_to_rerun(flagged, done, busy_document_ids(conn, list(TERMINAL_STATUSES)))


def compute_backlog() -> dict:
    _queue["ok"] = queue_reachable()  # asked once: when the queue is down the other lookups skip it instead of each timing out
    available = os.path.isdir(settings.source_root)
    files = sorted(source_file_set()) if available else []  # the 5-minute cached listing, not a fresh walk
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
        "loading": loader_status(),
        "queue_available": _queue["ok"],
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


def try_copy(rel_path: str) -> bool:
    try:
        copy_to_incoming(rel_path)
        return True
    except OSError:
        return False


def copy_in_background(batch: List[str], actor: str) -> None:
    """Runs in its own thread, so closing or refreshing the browser cannot stop it halfway."""
    failed: List[str] = []
    try:
        with ThreadPoolExecutor(max_workers=COPY_WORKERS) as pool:
            for rel_path, copied in zip(batch, pool.map(try_copy, batch)):
                _loader["copied" if copied else "failed"] += 1
                if not copied:
                    failed.append(rel_path)
    finally:
        with db() as conn:
            audit(conn, actor, "pipeline_load_batch", "pipeline",
                  {"copied": _loader["copied"], "failed": failed[:20], "total": len(batch)})
        _cache.clear()
        _loader["running"] = False


def loader_status() -> dict:
    """Progress of the background copy, for the dashboard."""
    return dict(_loader)


def load_batch(count: int, actor: str) -> dict:
    """Start copying the next unprocessed case files into incoming/ and return at once; the watcher then runs each
    file through the pipeline as it lands. The copy is a background thread (see copy_in_background)."""
    global _loader_thread
    if not os.path.isdir(settings.source_root):
        raise ActionError("the source folder is not mounted (set SOURCE_DIR in .env)", 503)
    with db() as conn:
        unfinished = unfinished_job_count(conn)
    if unfinished >= MAX_UNFINISHED_JOBS:
        raise ActionError(f"{unfinished} jobs are still unfinished; let the pipeline catch up first", 409)
    with _loader_lock:
        if _loader["running"]:
            done = _loader["copied"] + _loader["failed"]
            raise ActionError(f"still copying the previous batch ({done} of {_loader['total']} done)", 409)
        waiting = not_yet_loaded()
        batch = waiting[: max(1, min(count, BATCH_MAX))]
        _loader.update(running=True, total=len(batch), copied=0, failed=0)
        _loader_thread = threading.Thread(target=copy_in_background, args=(batch, actor), daemon=True)
        _loader_thread.start()
    return {"copied": len(batch), "failed": 0, "remaining": len(waiting) - len(batch), "background": True}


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
