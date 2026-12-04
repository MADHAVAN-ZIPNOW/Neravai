from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.db.connection import db
from app.services.failure_summary import summarize_failure

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])

JOB_COLUMNS = """
j.id, j.document_version_id, coalesce(j.file_name, v.file_name) AS file_name, j.status, j.current_stage,
j.retry_count, j.error_message, j.created_at, j.updated_at, j.completed_at, j.rollback_status,
coalesce(j.meta -> 'warnings', '[]'::jsonb) AS warnings
"""
JOB_FROM = "FROM ingestion_jobs j LEFT JOIN document_versions v ON v.id = j.document_version_id"


def with_failure(job: dict) -> dict:
    """Failed jobs also carry a plain-language reason and whether a retry can help."""
    failed = job["status"] in ("FAILED", "DEAD_LETTER")
    return {**job, "failure": summarize_failure(job["error_message"], job["current_stage"]) if failed else None}


@router.get("/jobs", summary="List ingestion jobs", description="Lists ingestion jobs newest first, optionally filtered by status, with limit (capped at 200) and offset paging; failed jobs include a plain-language failure reason. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def list_jobs(status: Optional[str] = None, limit: int = 50, offset: int = 0):
    where, params = ("WHERE j.status = %s", [status]) if status else ("", [])
    with db() as conn:
        items = conn.execute(
            f"SELECT {JOB_COLUMNS} {JOB_FROM} {where} ORDER BY j.id DESC LIMIT %s OFFSET %s",
            [*params, min(limit, 200), offset]).fetchall()
        total = conn.execute(f"SELECT count(*) AS n FROM ingestion_jobs j {where}", params).fetchone()["n"]
    return {"items": [with_failure(item) for item in items], "total": total}


@router.get("/jobs/{job_id}", summary="Get ingestion job details", description="Returns one ingestion job with its stage events, processing errors and test results. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401. An unknown job_id answers 404.", responses={401: {"description": "Invalid credentials"}, 404: {"description": "Job not found"}})
def get_job(job_id: int):
    with db() as conn:
        job = conn.execute(f"SELECT {JOB_COLUMNS} {JOB_FROM} WHERE j.id = %s", (job_id,)).fetchone()
        if not job:
            raise HTTPException(404, "job not found")
        events = conn.execute(
            "SELECT stage, status, message, duration_ms, created_at FROM job_events WHERE job_id = %s ORDER BY id",
            (job_id,)).fetchall()
        errors = conn.execute(
            "SELECT stage, page_number, error_type, message, retry_count, created_at FROM processing_errors "
            "WHERE job_id = %s ORDER BY id", (job_id,)).fetchall()
        tests = conn.execute(
            "SELECT test_name, passed, details FROM ingestion_test_results WHERE job_id = %s ORDER BY id",
            (job_id,)).fetchall()
    return {**with_failure(job), "events": events, "errors": errors, "tests": tests}


@router.get("/documents/{document_id}/jobs", summary="List jobs for document", description="Lists the ingestion jobs of every version of one document, newest first. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def document_jobs(document_id: int):
    with db() as conn:
        items = conn.execute(
            f"SELECT {JOB_COLUMNS} {JOB_FROM} WHERE v.document_id = %s ORDER BY j.id DESC", (document_id,)).fetchall()
    return {"items": items, "total": len(items)}


@router.get("/pipeline/stages", summary="List pipeline stage names", description="Returns the names of the ingestion pipeline stages. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def pipeline_stages():
    from app.pipeline.stage_names import STAGE_NAMES

    return STAGE_NAMES
