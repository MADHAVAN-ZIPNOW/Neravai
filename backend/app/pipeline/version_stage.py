import os

import psycopg

from app.db.connection import db
from app.db.documents_repo import create_version, find_version_by_hash, get_or_create_document
from app.db.jobs_repo import update_job
from app.pipeline.context import JobContext
from app.pipeline.errors import EarlyFinish


def duplicate_check(ctx: JobContext) -> None:
    with db() as conn:
        existing = find_version_by_hash(conn, ctx.meta["file_hash"])
    if not existing:
        return
    if existing["id"] == ctx.meta.get("reprocess_version_id"):
        return
    if existing["version_status"] == "FAILED":
        ctx.meta["reuse_version_id"] = existing["id"]  # earlier attempt failed: allow a clean retry
        ctx.save_meta()
        return
    raise EarlyFinish(
        "COMPLETED_WITH_WARNINGS",
        f"duplicate file: same content already ingested as '{existing['file_name']}' (version id {existing['id']})",
        "processed/_duplicates",
    )


def logical_key(rel_path: str, file_type: str) -> str:
    rel_dir = os.path.dirname(rel_path).replace("\\", "/").lower()
    stem = os.path.splitext(os.path.basename(rel_path))[0].lower()
    return f"{rel_dir}|{stem}|{file_type}"


def version_check(ctx: JobContext) -> None:
    rel_path, file_type = ctx.meta["rel_path"], ctx.meta["file_type"]
    file_name = os.path.basename(rel_path)
    try:
        with db() as conn:
            document_id = get_or_create_document(
                conn, logical_key(rel_path, file_type), ctx.meta.get("matter_name"), file_name, file_type
            )
            version_id = ctx.meta.get("reuse_version_id") or ctx.meta.get("reprocess_version_id")
            if not version_id:
                version_id = create_version(conn, document_id, file_name, ctx.source_path, ctx.meta["file_hash"])
            active = conn.execute(
                "SELECT version_number FROM document_versions WHERE document_id = %s AND version_status = 'ACTIVE'",
                (document_id,),
            ).fetchone()
            update_job(conn, ctx.job_id, document_version_id=version_id)
    except psycopg.errors.UniqueViolation:
        raise EarlyFinish("COMPLETED_WITH_WARNINGS", "duplicate file detected concurrently", "processed/_duplicates")
    ctx.meta["document_id"] = document_id
    ctx.save_meta()
    ctx.reload()
    if active:
        ctx.info("VERSION_CHECK", f"new version of an existing document; version {active['version_number']} "
                                  "stays active until the new one passes acceptance tests")


def job_created(ctx: JobContext) -> None:
    ctx.info("JOB_CREATED", f"job registered for document {ctx.document_id}, version {ctx.version_id}")
