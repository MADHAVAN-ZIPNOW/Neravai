from typing import Optional

from psycopg.types.json import Jsonb

TERMINAL_STATUSES = (
    "COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "DEAD_LETTER", "SUPERSEDED", "ARCHIVED",
)
JOB_FIELDS = {
    "document_version_id", "source_path", "status", "current_stage", "retry_count",
    "error_message", "completed_at", "file_name", "meta", "rollback_status",
}


def create_job(conn, source_path: str, file_name: str) -> int:
    row = conn.execute(
        "INSERT INTO ingestion_jobs (source_path, file_name) VALUES (%s, %s) RETURNING id",
        (source_path, file_name),
    ).fetchone()
    return row["id"]


def get_job(conn, job_id: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM ingestion_jobs WHERE id = %s", (job_id,)).fetchone()


def update_job(conn, job_id: int, **fields) -> None:
    unknown = set(fields) - JOB_FIELDS
    if unknown:
        raise ValueError(f"unknown job fields: {unknown}")
    assignments = ", ".join(f"{name} = %s" for name in fields)
    values = [Jsonb(v) if name == "meta" else v for name, v in fields.items()]
    conn.execute(
        f"UPDATE ingestion_jobs SET {assignments}, updated_at = now() WHERE id = %s",
        [*values, job_id],
    )


def add_event(conn, job_id: int, stage: str, status: str, message: Optional[str] = None,
              duration_ms: Optional[int] = None) -> int:
    row = conn.execute(
        "INSERT INTO job_events (job_id, stage, status, message, duration_ms) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (job_id, stage, status, message, duration_ms),
    ).fetchone()
    return row["id"]


def done_stages(conn, job_id: int) -> set:
    rows = conn.execute(
        "SELECT DISTINCT stage FROM job_events WHERE job_id = %s AND status = 'DONE'", (job_id,)
    ).fetchall()
    return {row["stage"] for row in rows}


def add_error(conn, job_id: int, version_id: Optional[int], stage: str, error_type: str,
              message: str, page_number: Optional[int] = None, retry_count: int = 0) -> None:
    conn.execute(
        "INSERT INTO processing_errors (job_id, document_version_id, stage, page_number, "
        "error_type, message, retry_count) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (job_id, version_id, stage, page_number, error_type, message[:4000], retry_count),
    )


def open_jobs(conn) -> list:
    return conn.execute(
        "SELECT id, source_path FROM ingestion_jobs WHERE NOT (status = ANY(%s)) ORDER BY id",
        (list(TERMINAL_STATUSES),),
    ).fetchall()


def stale_open_jobs(conn, minutes: int) -> list:
    """Unfinished jobs with no sign of life for a while (neither the job row nor its log has moved): parked.

    A long OCR or embedding stage logs progress but leaves the job row alone, so the log counts as activity too.
    """
    return conn.execute(
        "SELECT j.id, j.status, j.current_stage, j.file_name FROM ingestion_jobs j WHERE NOT (j.status = ANY(%s)) "
        "AND GREATEST(j.updated_at, coalesce((SELECT max(e.created_at) FROM job_events e WHERE e.job_id = j.id), "
        "j.updated_at)) < now() - make_interval(mins => %s) ORDER BY j.id",
        (list(TERMINAL_STATUSES), minutes),
    ).fetchall()


def audit(conn, actor: str, action: str, target: str, detail: Optional[dict] = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, %s, %s, %s)",
        (actor, action, target, Jsonb(detail or {})),
    )