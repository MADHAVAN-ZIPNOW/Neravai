from typing import Optional

from psycopg.types.json import Jsonb

from app.core.queueing import publish_job
from app.db.connection import db
from app.db.documents_repo import get_version, update_page, update_version
from app.db.jobs_repo import add_event, audit, get_job, update_job
from app.pipeline.stage_names import STAGE_NAMES
from app.services import cache_hooks

DROPPED_META = ("warnings", "chunk_tag", "structure", "reuse_version_id")
ALLOWED_DPI = (400, 600)


class ActionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code



def latest_job(conn, version_id: int) -> dict:
    job = conn.execute(
        "SELECT * FROM ingestion_jobs WHERE document_version_id = %s ORDER BY id DESC LIMIT 1", (version_id,)
    ).fetchone()
    if not job:
        raise ActionError("no job found for this document version", 404)
    return job


def create_resume_job(conn, version_id: int, start_stage: str) -> int:
    """New job for an existing version; every stage before start_stage is marked inherited-done."""
    previous = latest_job(conn, version_id)
    meta = {k: v for k, v in (previous["meta"] or {}).items() if k not in DROPPED_META}
    meta["reprocess_version_id"] = version_id
    job = conn.execute(
        "INSERT INTO ingestion_jobs (document_version_id, source_path, file_name, status, meta) "
        "VALUES (%s, %s, %s, 'QUEUED', %s) RETURNING id",
        (version_id, previous["source_path"], previous["file_name"], Jsonb(meta)),
    ).fetchone()["id"]
    for stage in STAGE_NAMES[:STAGE_NAMES.index(start_stage)]:
        add_event(conn, job, stage, "DONE", "inherited from earlier run")
    add_event(conn, job, "DETECTED", "INFO", f"re-run requested from {start_stage}")
    return job


def start_job(conn, version_id: int, start_stage: str, actor: str, action: str, detail: dict) -> int:
    job_id = create_resume_job(conn, version_id, start_stage)
    audit(conn, actor, action, f"version:{version_id}", {**detail, "job_id": job_id})
    return job_id


def get_page(conn, version_id: int, page_number: int) -> dict:
    page = conn.execute(
        "SELECT * FROM document_pages WHERE document_version_id = %s AND page_number = %s",
        (version_id, page_number)).fetchone()
    if not page:
        raise ActionError("page not found", 404)
    return page


def review_page(document_id: int, page_number: int, action: str, actor: str, dpi: Optional[int] = None) -> int:
    with db() as conn:
        document = conn.execute("SELECT * FROM documents WHERE id = %s", (document_id,)).fetchone()
        if not document:
            raise ActionError("document not found", 404)
        version_id = conn.execute(
            "SELECT max(id) AS id FROM document_versions WHERE document_id = %s", (document_id,)).fetchone()["id"]
        page = get_page(conn, version_id, page_number)
        if action == "approve":
            update_page(conn, version_id, page_number, ocr_status="APPROVED", review_reason=None,
                        table_status="OK" if page["table_status"] else None)
            stage = "LAYOUT_PROCESSING"
        elif action == "reject":
            update_page(conn, version_id, page_number, ocr_status="REJECTED", review_reason="rejected by reviewer")
            stage = "LAYOUT_PROCESSING"
        elif action == "reocr":
            if dpi not in ALLOWED_DPI:
                raise ActionError("dpi must be 400 or 600")
            update_page(conn, version_id, page_number, ocr_status=None, review_reason=None, needs_ocr=True,
                        ocr_dpi=dpi, text="")
            stage = "OCR_RUNNING"
        else:
            raise ActionError("unknown review action")
        job_id = start_job(conn, version_id, stage, actor, f"page_{action}",
                           {"document_id": document_id, "page_number": page_number, "dpi": dpi})
    publish_job(job_id)
    return job_id


def retry_job(job_id: int, actor: str) -> None:
    with db() as conn:
        job = get_job(conn, job_id)
        if not job:
            raise ActionError("job not found", 404)
        if job["status"] not in ("FAILED", "DEAD_LETTER"):
            raise ActionError("only FAILED or DEAD_LETTER jobs can be retried", 409)
        update_job(conn, job_id, status="QUEUED", retry_count=0, error_message=None, completed_at=None,
                   rollback_status="NOT_NEEDED")
        if job["document_version_id"]:
            version = get_version(conn, job["document_version_id"])
            if version["version_status"] == "FAILED":
                update_version(conn, version["id"], version_status="PROCESSING")
        add_event(conn, job_id, job["current_stage"] or "QUEUED", "RETRY", f"manual retry by {actor}")
        audit(conn, actor, "job_retry", f"job:{job_id}")
    publish_job(job_id)


def reprocess_document(document_id: int, actor: str) -> int:
    with db() as conn:
        version_id = conn.execute(
            "SELECT max(id) AS id FROM document_versions WHERE document_id = %s", (document_id,)).fetchone()["id"]
        if not version_id:
            raise ActionError("document has no version to reprocess", 404)
        job_id = start_job(conn, version_id, "EXTRACTING", actor, "document_reprocess", {"document_id": document_id})
    publish_job(job_id)
    return job_id


def delete_document(document_id: int, actor: str) -> None:
    """Removes database records only; original files are never deleted automatically."""
    with db() as conn:
        document = conn.execute("SELECT file_name FROM documents WHERE id = %s", (document_id,)).fetchone()
        if not document:
            raise ActionError("document not found", 404)
        conn.execute(
            "DELETE FROM ingestion_jobs WHERE document_version_id IN "
            "(SELECT id FROM document_versions WHERE document_id = %s)", (document_id,))
        conn.execute("DELETE FROM documents WHERE id = %s", (document_id,))
        audit(conn, actor, "document_delete", f"document:{document_id}", {"file_name": document["file_name"]})
    cache_hooks.document_deleted(document_id)  # after the commit: cached answers and retrievals that used this document go (never raises)
