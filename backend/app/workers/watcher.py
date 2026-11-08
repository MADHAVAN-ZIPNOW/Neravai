import logging
import os
import socket
import time
from typing import Dict, Tuple

from app.core.fsutil import data_dir, ensure_data_dirs, move_unique, prune_empty_dirs
from app.core.logging_setup import setup_logging
from app.core.queueing import connect, declare_topology, publish, JOBS_QUEUE
from app.core.redis_client import heartbeat
from app.db.connection import db
from app.db.jobs_repo import add_event, create_job, open_jobs, update_job

logger = logging.getLogger("watcher")
SCAN_SECONDS = 5
STABLE_SCANS = 2
SKIP_SUFFIXES = (".part", ".crdownload", ".partial")
NAME = f"watcher-{socket.gethostname()}"


def scan_incoming(seen: Dict[str, Tuple[int, float, int]]) -> list:
    """Return files whose size and mtime stopped changing (so copying has finished)."""
    ready, present = [], set()
    root = data_dir("incoming")
    for folder, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(folder, name)
            if name.startswith(".") or name.lower().endswith(SKIP_SUFFIXES):
                continue
            try:
                stat = os.stat(path)
            except OSError:
                continue
            present.add(path)
            signature = (stat.st_size, stat.st_mtime)
            previous = seen.get(path)
            count = previous[2] + 1 if previous and previous[:2] == signature else 1
            seen[path] = (*signature, count)
            if count >= STABLE_SCANS:
                ready.append(path)
    for gone in set(seen) - present:
        seen.pop(gone)
    return ready


def register(path: str, rel_path: str, channel) -> int:
    with db() as conn:
        job_id = create_job(conn, path, os.path.basename(path))
        update_job(conn, job_id, meta={"rel_path": rel_path})
        add_event(conn, job_id, "DETECTED", "DONE", f"detected {rel_path}")
    publish(channel, JOBS_QUEUE, {"job_id": job_id})
    return job_id


def claim(path: str, channel) -> None:
    rel_path = os.path.relpath(path, data_dir("incoming"))
    target = move_unique(path, "processing", rel_path)
    job_id = register(target, rel_path, channel)
    logger.info("job %s created for %s", job_id, rel_path)


def recover(channel) -> None:
    """After a restart: re-queue open jobs and adopt files stranded in processing/."""
    with db() as conn:
        jobs = open_jobs(conn)
    known = {j["source_path"] for j in jobs}
    for job in jobs:
        publish(channel, JOBS_QUEUE, {"job_id": job["id"]})
    root = data_dir("processing")
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".work")]  # .work and the .work_archive_* left by "start fresh"
        for name in files:
            path = os.path.join(folder, name)
            if path not in known:
                register(path, os.path.relpath(path, root), channel)
    logger.info("recovery: %d open job(s) re-queued", len(jobs))


def main() -> None:
    setup_logging()
    ensure_data_dirs()
    seen: Dict[str, Tuple[int, float, int]] = {}
    recovered = False
    while True:
        try:
            connection = connect()
            channel = connection.channel()
            declare_topology(channel)
            if not recovered:
                if os.environ.get("WATCHER_RECOVER", "true") == "true":
                    recover(channel)
                else:
                    logger.info("recovery skipped (WATCHER_RECOVER=false): open jobs stay parked")
                recovered = True
            while True:
                for path in scan_incoming(seen):
                    claim(path, channel)
                    seen.pop(path, None)
                prune_empty_dirs(data_dir("incoming"))
                heartbeat(NAME, "idle")
                connection.process_data_events(time_limit=SCAN_SECONDS)
        except Exception:
            logger.exception("watcher error; retrying in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
