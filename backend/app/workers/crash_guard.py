"""Stop a job that keeps killing its worker.

If a worker dies (segfault, out of memory, container stop) while holding a job, RabbitMQ delivers the message again,
marked `redelivered`. A job that crashes the process every time would then loop forever and block the queue.
Each redelivery is counted in the job's meta; past MAX_RETRIES deaths the job is dead-lettered for a person to look at.
"""
from app.core.config import settings
from app.db.connection import db
from app.db.jobs_repo import get_job, update_job


def record_worker_death(job_id: int) -> int:
    """Add one to the job's crash count and return the new total."""
    with db() as conn:
        job = get_job(conn, job_id)
        if not job:
            return 0
        meta = dict(job["meta"] or {})
        meta["worker_crashes"] = meta.get("worker_crashes", 0) + 1
        update_job(conn, job_id, meta=meta)
    return meta["worker_crashes"]


def is_crash_loop(crashes: int) -> bool:
    return crashes > settings.max_retries
