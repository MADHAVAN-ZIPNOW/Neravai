import json
import logging
import os
import socket
import threading
import time

from app.core.config import settings
from app.core.fsutil import ensure_data_dirs
from app.core.logging_setup import setup_logging
from app.core.queueing import (DEAD_QUEUE, EMBED_QUEUE, INDEX_QUEUE, JOBS_QUEUE, OCR_QUEUE, RETRY_DELAYS_MS,
                               connect, declare_topology, publish, retry_expiration_ms, retry_queue)
from app.core.redis_client import heartbeat, refresh_lock
from app.workers.crash_guard import is_crash_loop, record_worker_death
from app.db.connection import db
from app.db.jobs_repo import add_event, get_job, update_job
from app.pipeline.errors import RetryableError
from app.pipeline.runner import dead_letter, run_job

logger = logging.getLogger("worker")
QUEUE = os.environ.get("WORKER_QUEUE", JOBS_QUEUE)
# Jobs held by a worker (unacked) per queue. OCR jobs are long and CPU-heavy, so one at a time;
# index jobs are short database work, so a few in flight. Override with WORKER_PREFETCH.
PREFETCH_DEFAULTS = {OCR_QUEUE: 1, EMBED_QUEUE: 2, INDEX_QUEUE: 5}
PREFETCH = int(os.environ.get("WORKER_PREFETCH", PREFETCH_DEFAULTS.get(QUEUE, 1)))
NAME = f"worker-{QUEUE}-{socket.gethostname()}"
state = {"status": "idle", "job_id": None}


def heartbeat_loop() -> None:
    while True:
        try:
            heartbeat(NAME, state["status"], state["job_id"])
            if state["job_id"]:
                refresh_lock(f"job:{state['job_id']}")
        except Exception:
            logger.exception("heartbeat failed")
        time.sleep(15)


def schedule_retry(channel, job_id: int, error: Exception) -> None:
    with db() as conn:
        job = get_job(conn, job_id)
        attempt = job["retry_count"] + 1
        if attempt <= settings.max_retries:
            update_job(conn, job_id, retry_count=attempt, status="QUEUED", error_message=str(error)[:500])
            add_event(conn, job_id, job["current_stage"] or "QUEUED", "RETRY",
                      f"retry {attempt}/{settings.max_retries} in {RETRY_DELAYS_MS[min(attempt, 3) - 1] // 1000}s")
    if attempt <= settings.max_retries:
        publish(channel, retry_queue(attempt), {"job_id": job_id}, retry_expiration_ms(attempt))
        return
    dead_letter(job_id, str(error))
    publish(channel, DEAD_QUEUE, {"job_id": job_id, "error": str(error)[:500]})


def on_message(channel, method, _properties, body) -> None:
    job_id = json.loads(body)["job_id"]
    state.update(status="busy", job_id=job_id)
    try:
        if method.redelivered:  # the previous worker died while holding this job
            crashes = record_worker_death(job_id)
            if is_crash_loop(crashes):
                logger.error("job %s killed its worker %d times; dead-lettering it", job_id, crashes)
                dead_letter(job_id, f"worker process died {crashes} times while processing this job")
                publish(channel, DEAD_QUEUE, {"job_id": job_id, "error": "crash loop"})
                return
        if not run_job(job_id, QUEUE):
            logger.info("job %s is locked by another worker; re-queued for later", job_id)
            publish(channel, retry_queue(1), {"job_id": job_id})  # comes back after the lock frees
    except RetryableError as error:
        logger.warning("job %s will retry: %s", job_id, error)
        schedule_retry(channel, job_id, error)
    except Exception as error:
        logger.exception("job %s crashed", job_id)
        schedule_retry(channel, job_id, error)
    finally:
        state.update(status="idle", job_id=None)
        channel.basic_ack(method.delivery_tag)


def main() -> None:
    setup_logging()
    ensure_data_dirs()
    threading.Thread(target=heartbeat_loop, daemon=True).start()
    while True:
        try:
            connection = connect()
            channel = connection.channel()
            declare_topology(channel)
            channel.basic_qos(prefetch_count=PREFETCH)
            channel.basic_consume(QUEUE, on_message)
            logger.info("worker %s consuming %s (prefetch %d)", NAME, QUEUE, PREFETCH)
            channel.start_consuming()
        except Exception:
            logger.exception("worker connection lost; reconnecting in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
