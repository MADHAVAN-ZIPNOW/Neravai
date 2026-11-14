import json
import random
from typing import Optional

import pika

from app.core.config import settings

JOBS_QUEUE = "ingest.jobs"
OCR_QUEUE = "ingest.ocr"
EMBED_QUEUE = "ingest.embed"
INDEX_QUEUE = "ingest.index"
WORK_QUEUES = (OCR_QUEUE, EMBED_QUEUE, INDEX_QUEUE)  # heavy-stage queues, used only when STAGE_QUEUES_JSON maps stages to them
DEAD_QUEUE = "ingest.dead"
RETRY_DELAYS_MS = (10_000, 40_000, 160_000)


def retry_queue(attempt: int) -> str:
    return f"ingest.retry.{min(attempt, len(RETRY_DELAYS_MS))}"


def retry_expiration_ms(attempt: int) -> int:
    """Jittered delay (50-100% of the queue's delay) so retries of many jobs do not all return at the same second."""
    delay = RETRY_DELAYS_MS[min(attempt, len(RETRY_DELAYS_MS)) - 1]
    return int(delay * random.uniform(0.5, 1.0))


def connect() -> pika.BlockingConnection:
    params = pika.URLParameters(settings.rabbitmq_url)
    params.heartbeat = 0  # long OCR/embedding jobs block the connection loop
    params.blocked_connection_timeout = 300
    return pika.BlockingConnection(params)


def declare_topology(channel) -> None:
    channel.queue_declare(JOBS_QUEUE, durable=True)
    channel.queue_declare(DEAD_QUEUE, durable=True)
    for name in WORK_QUEUES:  # rejected or expired messages land in the dead-letter queue instead of vanishing
        channel.queue_declare(name, durable=True, arguments={
            "x-dead-letter-exchange": "", "x-dead-letter-routing-key": DEAD_QUEUE})
    for attempt, delay in enumerate(RETRY_DELAYS_MS, start=1):
        channel.queue_declare(
            retry_queue(attempt),
            durable=True,
            arguments={
                "x-message-ttl": delay,
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": JOBS_QUEUE,
            },
        )


def publish(channel, queue: str, payload: dict, expiration_ms: Optional[int] = None) -> None:
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=json.dumps(payload).encode(),
        properties=pika.BasicProperties(
            delivery_mode=2, expiration=str(expiration_ms) if expiration_ms else None),
    )


def purge_all() -> int:
    """Empty every ingestion queue. Used when starting fresh: old messages would point at jobs that no longer exist."""
    connection = connect()
    try:
        channel = connection.channel()
        declare_topology(channel)
        queues = [JOBS_QUEUE, DEAD_QUEUE, *WORK_QUEUES] + [retry_queue(n) for n in range(1, len(RETRY_DELAYS_MS) + 1)]
        return sum(channel.queue_purge(name).method.message_count for name in queues)
    finally:
        connection.close()


def publish_job(job_id: int, queue: str = JOBS_QUEUE) -> None:
    """Put a job on a queue (default: the main one; a worker there routes it on to the stage's own queue)."""
    connection = connect()
    try:
        channel = connection.channel()
        declare_topology(channel)
        publish(channel, queue, {"job_id": job_id})
    finally:
        connection.close()
