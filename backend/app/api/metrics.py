import base64
import json
import os
import urllib.request

from fastapi import APIRouter, Depends

from app.api.auth import current_user
from app.core.config import settings
from app.core.queueing import DEAD_QUEUE
from app.core.redis_client import get_redis, list_workers
from app.db.connection import db
from app.db.overview_repo import file_buckets
from app.services import quality_audit

router = APIRouter(prefix="/api")
REVIEW_PAGE_SQL = (
    "SELECT d.id AS document_id, d.file_name, p.page_number, p.ocr_confidence, p.ocr_status, p.review_reason, "
    "p.table_status FROM document_pages p JOIN document_versions v ON v.id = p.document_version_id "
    "JOIN documents d ON d.id = v.document_id "
    "WHERE v.id = (SELECT max(id) FROM document_versions WHERE document_id = d.id) AND "
)


def rabbit_queues() -> list:
    user, password = os.environ.get("RABBITMQ_DEFAULT_USER", ""), os.environ.get("RABBITMQ_DEFAULT_PASS", "")
    request = urllib.request.Request("http://rabbitmq:15672/api/queues/%2F")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except Exception:
        return []


def queue_depth() -> tuple:
    queues = [q for q in rabbit_queues() if q["name"].startswith("ingest.")]
    pending = sum(q.get("messages", 0) for q in queues if q["name"] != DEAD_QUEUE)
    dead = sum(q.get("messages", 0) for q in queues if q["name"] == DEAD_QUEUE)
    return queues, pending, dead


@router.get("/health", summary="Check service health", description="Public health check reporting whether Postgres, Redis and RabbitMQ are reachable; status is ok, or degraded if any is down. No login is needed and it does not raise errors for a down service.")
def health():
    status = {"postgres": "down", "redis": "down", "rabbitmq": "down"}
    try:
        with db() as conn:
            conn.execute("SELECT 1")
        status["postgres"] = "ok"
        get_redis().ping()
        status["redis"] = "ok"
    except Exception:
        pass
    status["rabbitmq"] = "ok" if rabbit_queues() else "down"
    return {"status": "ok" if all(v == "ok" for v in status.values()) else "degraded", **status}


@router.get("/me", summary="Get current user", description="Returns the signed-in account's username and role. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def me(user: dict = Depends(current_user)):
    return user


@router.get("/metrics/overview", dependencies=[Depends(current_user)], summary="Get pipeline overview metrics", description="Returns totals for pages, chunks and vectors, file buckets, unreadable chunk count, queue depth and dead-letter count. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def overview():
    with db() as conn:
        totals = conn.execute(
            "SELECT (SELECT count(*) FROM document_pages) AS pages_total, "
            "(SELECT count(*) FROM document_chunks WHERE embedding_model_version NOT LIKE '%%~staging%%') AS chunks_total, "
            "(SELECT count(embedding) FROM document_chunks WHERE embedding_model_version NOT LIKE '%%~staging%%') AS vectors_total"
        ).fetchone()
        files = file_buckets(conn)
    _queues, pending, dead = queue_depth()
    return {**totals, **files, "unreadable_chunks": quality_audit.audit()["garbled"],
            "queue_depth": pending, "dead_letter": dead}


@router.get("/metrics/queue", dependencies=[Depends(current_user)], summary="Get queue and worker metrics", description="Returns the RabbitMQ ingest queues with ready and unacknowledged counts, the dead-letter count and the known workers. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def queue_metrics():
    queues, _pending, dead = queue_depth()
    return {
        "queues": [{"name": q["name"], "messages_ready": q.get("messages_ready", 0),
                    "messages_unacked": q.get("messages_unacknowledged", 0)} for q in queues],
        "dead_letter": dead,
        "workers": [{"name": w["name"], "status": w["status"], "last_seen": w["last_seen"]} for w in list_workers()],
    }


@router.get("/metrics/ocr", dependencies=[Depends(current_user)], summary="Get OCR quality metrics", description="Returns the OCR page count, average confidence and up to 200 pages each that are low confidence, failed or need review. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def ocr_metrics():
    with db() as conn:
        summary = conn.execute(
            "SELECT count(*) AS pages_ocr, avg(ocr_confidence) AS avg_confidence FROM document_pages "
            "WHERE extraction_method = 'ocr'").fetchone()
        low = conn.execute(REVIEW_PAGE_SQL + "p.ocr_status = 'REVIEW' ORDER BY p.ocr_confidence LIMIT 200").fetchall()
        failed = conn.execute(REVIEW_PAGE_SQL + "p.ocr_status = 'OCR_FAILED' ORDER BY d.id DESC LIMIT 200").fetchall()
        review = conn.execute(
            REVIEW_PAGE_SQL + "(p.ocr_status = 'NEEDS_REVIEW' OR p.table_status = 'TABLE_NEEDS_REVIEW') "
            "ORDER BY d.id DESC, p.page_number LIMIT 200").fetchall()
    return {"pages_ocr": summary["pages_ocr"], "avg_confidence": float(summary["avg_confidence"] or 0),
            "low_confidence": low, "failed": failed, "needs_review": review}


@router.get("/metrics/database", dependencies=[Depends(current_user)], summary="Get vector database metrics", description="Returns chunk and vector counts, the HNSW embedding index status and size, the embedding model and version, and the database size in bytes. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def database_metrics():
    with db() as conn:
        counts = conn.execute(
            "SELECT count(*) AS chunks, count(embedding) AS vectors FROM document_chunks "
            "WHERE embedding_model_version NOT LIKE '%%~staging%%'").fetchone()
        index = conn.execute(
            "SELECT c.relname AS name, i.indisvalid AS valid, pg_relation_size(c.oid) AS size_bytes "
            "FROM pg_class c JOIN pg_index i ON i.indexrelid = c.oid WHERE c.relname = 'ix_chunks_embedding_hnsw'"
        ).fetchone()
        size = conn.execute("SELECT pg_database_size(current_database()) AS size").fetchone()["size"]
    return {**counts, "index": index or {"name": "ix_chunks_embedding_hnsw", "valid": False, "size_bytes": 0},
            "embedding_model": settings.embedding_model, "embedding_model_version": settings.embedding_model_version,
            "db_size_bytes": size}
