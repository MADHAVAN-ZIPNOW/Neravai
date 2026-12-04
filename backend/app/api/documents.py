from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.api.jobs import JOB_COLUMNS, JOB_FROM
from app.db.connection import db
from app.pipeline.text_quality import assess

router = APIRouter(prefix="/api/documents", dependencies=[Depends(current_user)])
LIVE_CHUNKS = "c.document_version_id = v.id AND c.embedding_model_version NOT LIKE '%%~staging%%'"

LIST_SQL = f"""
SELECT d.id, v.id AS version_id, d.file_name, d.matter_name, d.file_type, v.version_number, v.version_status,
       j.id AS job_id, j.status AS job_status, j.current_stage, v.page_count,
       (SELECT count(*) FROM document_chunks c WHERE {LIVE_CHUNKS}) AS chunk_count,
       (SELECT count(c.embedding) FROM document_chunks c WHERE {LIVE_CHUNKS}) AS embedding_count,
       v.created_at, j.completed_at
FROM documents d
JOIN LATERAL (SELECT * FROM document_versions WHERE document_id = d.id ORDER BY id DESC LIMIT 1) v ON true
LEFT JOIN LATERAL (SELECT * FROM ingestion_jobs WHERE document_version_id = v.id ORDER BY id DESC LIMIT 1) j ON true
WHERE (%(status)s::text IS NULL OR j.status = %(status)s OR v.version_status = %(status)s)
  AND (%(q)s::text IS NULL OR d.file_name ILIKE %(like)s OR d.matter_name ILIKE %(like)s)
"""


@router.get("", summary="List documents",
    description=(
        "Lists documents with their latest version and job status, filtered by status and a file or matter name search, with limit (max 200) and offset. Any signed-in user."
    ),
    responses={401: {"description": "Missing or invalid credentials."}})
def list_documents(status: Optional[str] = None, q: Optional[str] = None, limit: int = 50, offset: int = 0):
    params = {"status": status or None, "q": q or None, "like": f"%{q}%" if q else None,
              "limit": min(limit, 200), "offset": offset}
    with db() as conn:
        items = conn.execute(LIST_SQL + " ORDER BY d.id DESC LIMIT %(limit)s OFFSET %(offset)s", params).fetchall()
        total = conn.execute(f"SELECT count(*) AS n FROM ({LIST_SQL}) t", params).fetchone()["n"]
    return {"items": items, "total": total}


@router.get("/{document_id}", summary="Get document details",
    description=(
        "Returns one document with its versions, latest ingestion job and chunk counts. Any signed-in user; answers 404 if the document does not exist."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "Document not found."}})
def get_document(document_id: int):
    with db() as conn:
        document = conn.execute("SELECT * FROM documents WHERE id = %s", (document_id,)).fetchone()
        if not document:
            raise HTTPException(404, "document not found")
        versions = conn.execute(
            "SELECT v.id, v.version_number, v.version_status, v.file_name, v.page_count, v.created_at, "
            "v.indexed_at, v.archived_at, v.alternate_of_version_id, (v.id = d.active_version_id) AS is_active, "
            "(SELECT count(*) FROM document_chunks c WHERE c.document_version_id = v.id "
            " AND c.embedding_model_version NOT LIKE '%%~staging%%') AS chunk_count "
            "FROM document_versions v JOIN documents d ON d.id = v.document_id "
            "WHERE v.document_id = %s ORDER BY v.version_number DESC", (document_id,)).fetchall()
        latest = conn.execute(
            f"SELECT {JOB_COLUMNS} {JOB_FROM} WHERE v.document_id = %s ORDER BY j.id DESC LIMIT 1",
            (document_id,)).fetchone()
        summary = conn.execute(
            LIST_SQL + " AND d.id = %(doc_id)s",
            {"status": None, "q": None, "like": None, "doc_id": document_id}).fetchone()
    return {**document, **(summary or {}), "id": document["id"], "versions": versions, "latest_job": latest}


def latest_version_id(conn, document_id: int) -> int:
    row = conn.execute("SELECT max(id) AS id FROM document_versions WHERE document_id = %s", (document_id,)).fetchone()
    if not row["id"]:
        raise HTTPException(404, "document has no versions")
    return row["id"]


@router.get("/{document_id}/pages", summary="List pages of a document",
    description=(
        "Lists the pages of the latest version with extraction method, OCR status and a text preview. Any signed-in user; answers 404 if the document has no versions."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "Document has no versions."}})
def get_pages(document_id: int):
    with db() as conn:
        version_id = latest_version_id(conn, document_id)
        return conn.execute(
            "SELECT page_number, extraction_method, ocr_confidence, ocr_status, layout_type, review_reason, "
            "table_status, ocr_dpi, left(coalesce(text, ''), 300) AS text_preview "
            "FROM document_pages WHERE document_version_id = %s ORDER BY page_number", (version_id,)).fetchall()


@router.get("/{document_id}/chunks", summary="List chunks of a document",
    description=(
        "Lists the live chunks of the latest version with embedding details and text quality, using limit (max 200) and offset. Any signed-in user; answers 404 if the document has no versions."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "Document has no versions."}})
def get_chunks(document_id: int, limit: int = 50, offset: int = 0):
    with db() as conn:
        version_id = latest_version_id(conn, document_id)
        items = conn.execute(
            "SELECT id, document_id, document_version_id, chunk_index, start_page, end_page, section_title, "
            "paragraph_numbers, token_count, content_hash, embedding_model, embedding_model_version, "
            "(embedding IS NOT NULL) AS has_embedding, vector_dims(embedding) AS embedding_dims, created_at, "
            "metadata, content "
            "FROM document_chunks "
            "WHERE document_version_id = %s AND embedding_model_version NOT LIKE '%%~staging%%' "
            "ORDER BY chunk_index LIMIT %s OFFSET %s", (version_id, min(limit, 200), offset)).fetchall()
        total = conn.execute(
            "SELECT count(*) AS n FROM document_chunks WHERE document_version_id = %s "
            "AND embedding_model_version NOT LIKE '%%~staging%%'", (version_id,)).fetchone()["n"]
    items = [{**item, "text_quality": assess(item["content"]).as_dict()} for item in items]
    return {"items": items, "total": total}
