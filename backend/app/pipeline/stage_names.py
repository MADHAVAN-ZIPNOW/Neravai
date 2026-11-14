import json
import os

from app.core.queueing import JOBS_QUEUE

# Ordered pipeline stages (DETECTED happens in the watcher, COMPLETED in the finisher).
STAGE_NAMES = [
    "DETECTED", "VALIDATING", "NORMALIZING", "DUPLICATE_CHECK", "VERSION_CHECK", "JOB_CREATED",
    "EXTRACTING", "OCR_RUNNING", "OCR_QUALITY", "CLEANING", "LAYOUT_PROCESSING", "STRUCTURING",
    "PARAGRAPH_GROUPING", "CHUNKING", "CHUNK_QUALITY", "EMBEDDING", "INDEXING", "VERSION_CLEANUP",
    "ACCEPTANCE_TESTING", "COMPLETED",
]

# Job status shown while each stage runs.
STAGE_STATUS = {
    "VALIDATING": "VALIDATING", "NORMALIZING": "VALIDATING", "DUPLICATE_CHECK": "VALIDATING",
    "VERSION_CHECK": "VALIDATING", "JOB_CREATED": "QUEUED", "EXTRACTING": "EXTRACTING",
    "OCR_RUNNING": "OCR_RUNNING", "OCR_QUALITY": "OCR_RUNNING", "CLEANING": "CLEANING",
    "LAYOUT_PROCESSING": "LAYOUT_PROCESSING", "STRUCTURING": "STRUCTURING",
    "PARAGRAPH_GROUPING": "STRUCTURING", "CHUNKING": "CHUNKING", "CHUNK_QUALITY": "CHUNKING",
    "EMBEDDING": "EMBEDDING", "INDEXING": "INDEXING", "VERSION_CLEANUP": "INDEXING",
    "ACCEPTANCE_TESTING": "ACCEPTANCE_TESTING",
}

# Stage -> queue. Unset means everything runs on one queue. To split, map heavy stages to their own queues
# (env STAGE_QUEUES_JSON='{"OCR_RUNNING":"ingest.ocr","EMBEDDING":"ingest.embed"}') and start a worker per queue
# (WORKER_QUEUE=...). Unmapped stages stay on ingest.jobs; consecutive stages with the same queue run in place.
STAGE_QUEUES = json.loads(os.environ.get("STAGE_QUEUES_JSON") or "{}")


def queue_for(stage: str) -> str:
    return STAGE_QUEUES.get(stage, JOBS_QUEUE)
