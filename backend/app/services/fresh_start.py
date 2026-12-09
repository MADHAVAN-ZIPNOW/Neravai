"""Start from a clean slate: empty the vector DB and everything the pipeline recorded, then load again.

Nothing here is a hard delete of files: the pipeline's own copies are MOVED into data/_archive/<time>, so a
person can delete that folder when sure. The unprocessed source files, the users and the audit log are untouched.
"""
import os
import shutil
from datetime import datetime, timezone
from typing import Dict, Optional

from app.core.fsutil import data_dir, ensure_data_dirs
from app.core.queueing import purge_all
from app.core.redis_client import get_redis
from app.db.connection import db
from app.db.jobs_repo import audit
from app.services import cache_hooks
from app.services.job_actions import ActionError
from app.services.pipeline_control import unfinished_job_count

CONFIRM_PHRASE = "START FRESH"
ARCHIVE_FOLDER = "_archive"
# Every table the pipeline fills. They reference each other, so they are emptied together in one step.
TABLES = ("document_chunks", "document_blocks", "document_pages", "ingestion_test_results", "processing_errors",
          "job_events", "ingestion_jobs", "document_versions", "documents")
WORK_FOLDER = os.path.join("processing", ".work")  # pages converted to PDF while a file is processed
FILES_TO_ARCHIVE = ("processed", "failed", "quarantine", "images", "images_rejected", WORK_FOLDER)
REDIS_PREFIXES = ("images:", "pipeline:rerun:")

COUNTS_SQL = (
    "SELECT (SELECT count(*) FROM documents) AS documents, (SELECT count(*) FROM document_pages) AS pages, "
    "(SELECT count(*) FROM document_chunks) AS chunks, (SELECT count(embedding) FROM document_chunks) AS vectors, "
    "(SELECT count(*) FROM ingestion_jobs) AS jobs"
)


def require_phrase(text: str) -> None:
    if text.strip() != CONFIRM_PHRASE:
        raise ActionError(f"type {CONFIRM_PHRASE} to confirm", 400)


def count_files(folder: str) -> int:
    return sum(len(names) for _current, _dirs, names in os.walk(data_dir(folder)))


IGNORED_SUFFIXES = (".part", ".crdownload", ".partial")  # the watcher skips these too


def count_waiting(folder: str) -> int:
    """Files the watcher would really pick up. It ignores hidden and half-copied files, so they must not block."""
    return sum(1 for _current, _dirs, names in os.walk(data_dir(folder)) for name in names
               if not name.startswith(".") and not name.lower().endswith(IGNORED_SUFFIXES))


def archive_target(root: str, stamp: str, folder: str) -> str:
    if folder == WORK_FOLDER:
        # Kept inside the same Docker volume as the original, so this is an instant rename, not a slow copy across
        # to the Windows share. The watcher's recovery scan skips folders that start with ".work".
        return os.path.join(data_dir("processing"), f".work_archive_{stamp}")
    return os.path.join(root, folder.replace(os.sep, "_"))


def blocked_reason(unfinished_jobs: int, files_waiting: int) -> Optional[str]:
    """Starting fresh is refused while work is in flight: it would be wiped halfway through."""
    if unfinished_jobs:
        return f"{unfinished_jobs} job(s) are still unfinished. Wait for them to finish, then start fresh."
    if files_waiting:
        return f"{files_waiting} file(s) are waiting in the incoming folder. Let the pipeline take them first."
    return None


def preview() -> dict:
    """What starting fresh would remove and move, with the reason it cannot run right now (if any)."""
    with db() as conn:
        counts = conn.execute(COUNTS_SQL).fetchone()
        unfinished = unfinished_job_count(conn)
    files = {folder: count_files(folder) for folder in FILES_TO_ARCHIVE}
    waiting = count_waiting("incoming")
    return {**counts, "files": files, "archive_folder": os.environ.get("DATA_DIR", "data") + "\\" + ARCHIVE_FOLDER,
            "blocked_reason": blocked_reason(unfinished, waiting)}


def archive_files(stamp: str) -> Dict[str, int]:
    """Move (not delete) the pipeline's file copies into data/_archive/<stamp>/."""
    root = os.path.join(data_dir(ARCHIVE_FOLDER), stamp)
    moved: Dict[str, int] = {}
    for folder in FILES_TO_ARCHIVE:
        source = data_dir(folder)
        count = count_files(folder)
        if count == 0:
            continue
        os.makedirs(root, exist_ok=True)
        shutil.move(source, archive_target(root, stamp, folder))
        moved[folder] = count
    ensure_data_dirs()  # the emptied folders are needed again straight away
    os.makedirs(data_dir(WORK_FOLDER), exist_ok=True)
    return moved


def clear_redis_markers() -> None:
    client = get_redis()
    for prefix in REDIS_PREFIXES:
        for key in client.scan_iter(f"{prefix}*"):
            client.delete(key)


def start_fresh(confirm: str, actor: str) -> dict:
    require_phrase(confirm)
    before = preview()
    if before["blocked_reason"]:
        raise ActionError(before["blocked_reason"], 409)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    with db() as conn:  # one transaction: either every table is emptied or none is
        conn.execute("TRUNCATE TABLE " + ", ".join(TABLES) + " RESTART IDENTITY")
        audit(conn, actor, "pipeline_start_fresh", "pipeline",
              {"archive": stamp, **{key: before[key] for key in ("documents", "pages", "chunks", "vectors", "jobs")}})
    cache_hooks.everything_changed("start_fresh")  # ids restart from 1: no cached answer may outlive the data it came from (never raises)
    archived = archive_files(stamp)
    clear_redis_markers()
    purged = purge_all()
    return {"removed": {key: before[key] for key in ("documents", "pages", "chunks", "vectors", "jobs")},
            "archived_files": archived, "archive_folder": before["archive_folder"] + "\\" + stamp,
            "queue_messages_purged": purged}
