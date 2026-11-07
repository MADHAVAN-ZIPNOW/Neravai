import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

from app.core.fsutil import move_unique
from app.core.queueing import JOBS_QUEUE, publish_job
from app.core.redis_client import acquire_lock, release_lock
from app.db.connection import db
from app.db.documents_repo import count_pages_needing_ocr, get_version, update_version
from app.db.jobs_repo import TERMINAL_STATUSES, add_error, done_stages
from app.pipeline.acceptance_stage import acceptance
from app.pipeline.chunk_stage import chunk, chunk_quality
from app.pipeline.clean_stage import clean
from app.pipeline.context import JobContext
from app.pipeline.embed_stage import embed
from app.pipeline.errors import EarlyFinish, PermanentError, RetryableError
from app.pipeline.extract_stage import extract
from app.pipeline.index_stage import indexing, version_cleanup
from app.pipeline.intake_stage import validate
from app.pipeline.layout_stage import layout
from app.pipeline.normalize_stage import normalize
from app.pipeline.ocr_stage import ocr_quality, run_ocr
from app.pipeline.rollback import rollback_new_version
from app.pipeline.stage_names import STAGE_STATUS, queue_for
from app.pipeline.structure_stage import group_paragraphs, structure
from app.pipeline.version_stage import duplicate_check, job_created, version_check

logger = logging.getLogger(__name__)

STAGES = [
    ("VALIDATING", validate), ("NORMALIZING", normalize), ("DUPLICATE_CHECK", duplicate_check),
    ("VERSION_CHECK", version_check), ("JOB_CREATED", job_created), ("EXTRACTING", extract),
    ("OCR_RUNNING", run_ocr), ("OCR_QUALITY", ocr_quality), ("CLEANING", clean),
    ("LAYOUT_PROCESSING", layout), ("STRUCTURING", structure), ("PARAGRAPH_GROUPING", group_paragraphs),
    ("CHUNKING", chunk), ("CHUNK_QUALITY", chunk_quality), ("EMBEDDING", embed),
    ("INDEXING", indexing), ("VERSION_CLEANUP", version_cleanup), ("ACCEPTANCE_TESTING", acceptance),
]


def now() -> datetime:
    return datetime.now(timezone.utc)


def move_source(ctx: JobContext, destination: str) -> str:
    source = ctx.source_path
    if not os.path.exists(source):
        return source
    target = move_unique(source, destination, ctx.meta["rel_path"])
    if ctx.meta.get("normalized_pdf") == source:
        ctx.meta["normalized_pdf"] = target
    return target


def keep_work_dir(ctx: JobContext) -> bool:
    pdf = ctx.meta.get("normalized_pdf")
    return bool(pdf) and pdf.startswith(ctx.work_dir)  # converted PDF is needed for later re-OCR/reprocess


def finish(ctx: JobContext, status: str, message: str, destination: str) -> None:
    target = move_source(ctx, destination)
    with db() as conn:
        if ctx.version_id:
            update_version(conn, ctx.version_id, storage_key=target)
    ctx.set_job(status=status, source_path=target, completed_at=now(), meta=ctx.meta,
                error_message=message if status != "COMPLETED" else None)
    ctx.event("COMPLETED", status, message)
    if not (status.startswith("COMPLETED") and keep_work_dir(ctx)):
        ctx.clean_work_dir()


def fail(ctx: JobContext, stage: str, message: str, destination: str, status: str = "FAILED") -> None:
    if ctx.meta.get("chunk_tag") and ctx.job["rollback_status"] == "NOT_NEEDED" and ctx.version_id:
        rollback_new_version(ctx.job_id, ctx.version_id, ctx.meta["chunk_tag"])
    elif ctx.version_id:
        with db() as conn:
            if get_version(conn, ctx.version_id)["version_status"] != "ACTIVE":
                update_version(conn, ctx.version_id, version_status="FAILED")
    ctx.reload()
    target = move_source(ctx, destination)
    ctx.set_job(status=status, source_path=target, completed_at=now(), meta=ctx.meta, error_message=message)
    ctx.event("COMPLETED", status, message)
    ctx.clean_work_dir()


def dead_letter(job_id: int, message: str) -> None:
    ctx = JobContext(job_id)
    with db() as conn:
        add_error(conn, job_id, ctx.version_id, ctx.job["current_stage"] or "UNKNOWN", "DEAD_LETTER", message,
                  retry_count=ctx.job["retry_count"])
    fail(ctx, ctx.job["current_stage"] or "UNKNOWN", f"gave up after retries: {message}", "failed", "DEAD_LETTER")


def run_stage(ctx: JobContext, name: str, handler) -> None:
    ctx.set_job(status=STAGE_STATUS[name], current_stage=name)
    ctx.event(name, "STARTED")
    started = time.monotonic()
    handler(ctx)
    ctx.event(name, "DONE", None, int((time.monotonic() - started) * 1000))
    ctx.reload()


def stage_is_noop(ctx: JobContext, name: str) -> bool:
    """A stage with nothing to do runs in place instead of hopping queues (native-text files skip the OCR queue)."""
    if name != "OCR_RUNNING" or not ctx.version_id:
        return False
    with db() as conn:
        return count_pages_needing_ocr(conn, ctx.version_id) == 0


def run_pipeline(ctx: JobContext, queue: str) -> Optional[str]:
    """Runs stages owned by `queue`. Returns the queue of the next stage when another worker type owns it."""
    with db() as conn:
        finished = done_stages(conn, ctx.job_id)
    for name, handler in STAGES:
        if name in finished:
            continue
        target_queue = queue_for(name)
        if target_queue != queue and not stage_is_noop(ctx, name):
            ctx.info(name, f"queued for {target_queue}")  # also marks the start of the queue wait
            return target_queue
        try:
            run_stage(ctx, name, handler)
        except EarlyFinish as early:
            ctx.event(name, "DONE", str(early))
            finish(ctx, early.status, str(early), early.destination)
            return
        except PermanentError as error:
            with db() as conn:
                add_error(conn, ctx.job_id, ctx.version_id, name, "PERMANENT", str(error))
            ctx.event(name, "FAILED", str(error))
            fail(ctx, name, str(error), error.destination)
            return
        except Exception as error:
            with db() as conn:
                add_error(conn, ctx.job_id, ctx.version_id, name, type(error).__name__, str(error),
                          retry_count=ctx.job["retry_count"])
            ctx.event(name, "FAILED", str(error))
            raise RetryableError(f"{name}: {error}") from error
    warnings = ctx.meta.get("warnings", [])
    status = "COMPLETED_WITH_WARNINGS" if warnings else "COMPLETED"
    finish(ctx, status, "; ".join(warnings) or "indexed and verified", "processed")
    return None


def run_job(job_id: int, queue: str = JOBS_QUEUE) -> bool:
    """Returns False when another worker holds the job lock (caller re-queues it).

    The hand-off to the next stage's queue is published after the lock is released, so the receiving worker
    never finds the job still locked. If that publish fails, the job is retried from its last finished stage.
    """
    if not acquire_lock(f"job:{job_id}"):
        return False
    next_queue = None
    try:
        ctx = JobContext(job_id)
        if ctx.job["status"] not in TERMINAL_STATUSES:
            next_queue = run_pipeline(ctx, queue)
    finally:
        release_lock(f"job:{job_id}")
    if next_queue:
        publish_job(job_id, next_queue)
    return True
