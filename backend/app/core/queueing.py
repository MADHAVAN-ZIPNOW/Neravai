import json

import pika

from app.core.config import settings

JOBS_QUEUE = "ingest.jobs"
DEAD_QUEUE = "ingest.dead"
RETRY_DELAYS_MS = (10_000, 40_000, 160_000)


def retry_queue(attempt: int) -> str:
    return f"ingest.retry.{min(attempt, len(RETRY_DELAYS_MS))}"


def connect() -> pika.BlockingConnection:
    params = pika.URLParameters(settings.rabbitmq_url)
    params.heartbeat = 0  # long OCR/embedding jobs block the connection loop
    params.blocked_connection_timeout = 300
    return pika.BlockingConnection(params)


def declare_topology(channel) -> None:
    channel.queue_declare(JOBS_QUEUE, durable=True)
    channel.queue_declare(DEAD_QUEUE, durable=True)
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


def publish(channel, queue: str, payload: dict) -> None:
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=json.dumps(payload).encode(),
        properties=pika.BasicProperties(delivery_mode=2),
    )


def publish_job(job_id: int) -> None:
    connection = connect()
    try:
        channel = connection.channel()
        declare_topology(channel)
        publish(channel, JOBS_QUEUE, {"job_id": job_id})
    finally:
        connection.close()
