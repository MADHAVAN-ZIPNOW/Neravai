from app.core.config import settings
from app.db.chunks_repo import chunk_counts
from app.db.connection import db
from app.pipeline.chunk_stage import chunk_tag
from app.pipeline.context import JobContext
from app.pipeline.errors import RetryableError


def indexing(ctx: JobContext) -> None:
    """Verify the vectors are complete. Nothing becomes searchable until acceptance passes."""
    tag = chunk_tag(ctx)
    with db() as conn:
        counts = chunk_counts(conn, ctx.version_id, tag)
        wrong_dims = conn.execute(
            "SELECT count(*) AS n FROM document_chunks WHERE document_version_id = %s "
            "AND embedding_model_version = %s AND vector_dims(embedding) <> %s",
            (ctx.version_id, tag, settings.embedding_dim)).fetchone()["n"]
    if counts["embedded"] != counts["chunks"] or wrong_dims:
        raise RetryableError(f"incomplete vectors: {counts['embedded']}/{counts['chunks']} embedded, "
                             f"{wrong_dims} wrong dimension")
    ctx.info("INDEXING", f"{counts['chunks']} vectors verified")


def version_cleanup(ctx: JobContext) -> None:
    """Non-destructive: old versions and their vectors stay until the acceptance tests pass."""
    with db() as conn:
        others = conn.execute(
            "SELECT version_number, version_status FROM document_versions "
            "WHERE document_id = %s AND id <> %s ORDER BY version_number", (ctx.document_id, ctx.version_id)
        ).fetchall()
    if others:
        listing = ", ".join(f"v{o['version_number']} {o['version_status']}" for o in others)
        ctx.info("VERSION_CLEANUP", f"older versions kept until acceptance passes ({listing})")
    else:
        ctx.info("VERSION_CLEANUP", "no older versions")
