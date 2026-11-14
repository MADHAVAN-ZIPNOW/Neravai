import logging

from app.db.chunks_repo import delete_tagged_chunks
from app.db.connection import db
from app.db.documents_repo import get_version, update_version
from app.db.jobs_repo import update_job

logger = logging.getLogger(__name__)


def rollback_new_version(job_id: int, version_id: int, tag: str) -> str:
    """Remove the chunks this job wrote and prove the previously live version is untouched."""
    try:
        with db() as conn:
            delete_tagged_chunks(conn, version_id, tag)
            version = get_version(conn, version_id)
            if version["version_status"] != "ACTIVE":
                update_version(conn, version_id, version_status="FAILED")
            left = conn.execute(
                "SELECT count(*) AS n FROM document_chunks WHERE document_version_id = %s "
                "AND embedding_model_version = %s", (version_id, tag)).fetchone()["n"]
            live = conn.execute("SELECT active_version_id FROM documents WHERE id = %s",
                                (version["document_id"],)).fetchone()["active_version_id"]
            live_ok = True
            if live:
                live_ok = conn.execute("SELECT version_status FROM document_versions WHERE id = %s",
                                       (live,)).fetchone()["version_status"] == "ACTIVE"
        status = "ROLLED_BACK" if left == 0 and live_ok else "ROLLBACK_FAILED"
    except Exception:
        logger.exception("rollback failed for job %s", job_id)
        status = "ROLLBACK_FAILED"
    with db() as conn:
        update_job(conn, job_id, rollback_status=status)
    return status
