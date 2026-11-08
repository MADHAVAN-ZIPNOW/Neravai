from typing import Optional

from psycopg.types.json import Jsonb

from app.core.config import settings
from app.db.vector_copy import write_embeddings
from app.pipeline.case_metadata import chunk_facts


def vector_literal(values) -> str:
    return "[" + ",".join(f"{float(v):.7g}" for v in values) + "]"


def live_tag() -> str:
    return settings.embedding_model_version


def staging_tag(job_id: int) -> str:
    return f"{settings.embedding_model_version}~staging{job_id}"


def file_metadata(conn, version_id: int) -> dict:
    """File-level facts copied onto every chunk so a chunk is self-describing."""
    row = conn.execute(
        "SELECT d.id AS document_id, d.file_name, d.file_type, d.matter_name, "
        "split_part(d.logical_key, '|', 1) AS folder_path, v.version_number, v.file_hash, v.page_count, "
        "v.created_at FROM document_versions v JOIN documents d ON d.id = v.document_id WHERE v.id = %s",
        (version_id,)).fetchone()
    row["ingested_at"] = row.pop("created_at").isoformat()
    return row


def chunk_metadata(file_meta: dict, chunk: dict) -> dict:
    metadata = {
        **file_meta,
        **chunk_facts(chunk["content"]),  # language, has_table, id_number_flags
        "chunk_index": chunk["chunk_index"], "start_page": chunk["start_page"], "end_page": chunk["end_page"],
        "section_title": chunk.get("section_title"), "paragraph_numbers": chunk.get("paragraph_numbers") or [],
        "token_count": chunk["token_count"], "content_hash": chunk["content_hash"],
    }
    if chunk.get("text_quality"):  # set by the chunk-quality stage: verdict, score and reasons for the text
        metadata["text_quality"] = chunk["text_quality"]
    return metadata


def replace_chunks(conn, document_id: int, version_id: int, chunks: list, tag: str,
                   document_facts: Optional[dict] = None) -> None:
    """Swap in this version's chunks. `document_facts` (case number, court, petition title...) goes on every chunk."""
    conn.execute(
        "DELETE FROM document_chunks WHERE document_version_id = %s AND embedding_model_version = %s",
        (version_id, tag),
    )
    file_meta = {**file_metadata(conn, version_id), **(document_facts or {})}
    rows = [
        (document_id, version_id, chunk["chunk_index"], chunk["start_page"], chunk["end_page"],
         chunk.get("section_title"), chunk.get("paragraph_numbers") or [], chunk["content"],
         chunk["token_count"], chunk["content_hash"], settings.embedding_model, tag,
         Jsonb(chunk_metadata(file_meta, chunk)))
        for chunk in chunks
    ]
    with conn.cursor() as cursor:  # executemany sends the rows pipelined: one network wait, not one per chunk
        cursor.executemany(
            "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, "
            "end_page, section_title, paragraph_numbers, content, token_count, content_hash, "
            "embedding_model, embedding_model_version, metadata) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", rows)


def load_chunks(conn, version_id: int, tag: str) -> list:
    return conn.execute(
        "SELECT id, chunk_index, start_page, end_page, section_title, paragraph_numbers, content, "
        "token_count, content_hash FROM document_chunks "
        "WHERE document_version_id = %s AND embedding_model_version = %s ORDER BY chunk_index",
        (version_id, tag),
    ).fetchall()


def fetch_unembedded(conn, version_id: int, tag: str, limit: int) -> list:
    return conn.execute(
        "SELECT id, content, content_hash, section_title FROM document_chunks "
        "WHERE document_version_id = %s AND embedding_model_version = %s AND embedding IS NULL "
        "ORDER BY chunk_index LIMIT %s",
        (version_id, tag, limit),
    ).fetchall()


def set_embeddings(conn, items: list) -> int:
    """Store (chunk id, vector) pairs in one bulk write; returns how many chunks were updated."""
    return write_embeddings(conn, items, settings.embedding_dim)


def chunk_counts(conn, version_id: int, tag: str) -> dict:
    return conn.execute(
        "SELECT count(*) AS chunks, count(embedding) AS embedded FROM document_chunks "
        "WHERE document_version_id = %s AND embedding_model_version = %s",
        (version_id, tag),
    ).fetchone()


def delete_tagged_chunks(conn, version_id: int, tag: str) -> int:
    return conn.execute(
        "DELETE FROM document_chunks WHERE document_version_id = %s AND embedding_model_version = %s",
        (version_id, tag),
    ).rowcount


def promote_staging(conn, version_id: int, staged: str) -> None:
    """Swap freshly validated staged chunks in place of the live ones."""
    delete_tagged_chunks(conn, version_id, live_tag())
    conn.execute(
        "UPDATE document_chunks SET embedding_model_version = %s "
        "WHERE document_version_id = %s AND embedding_model_version = %s",
        (live_tag(), version_id, staged),
    )


def activate_version(conn, document_id: int, version_id: int) -> list:
    """Make version_id the only active version and drop old vectors. Returns archived version ids."""
    old_ids = [r["id"] for r in conn.execute(
        "SELECT id FROM document_versions WHERE document_id = %s AND id <> %s "
        "AND version_status IN ('ACTIVE', 'SUPERSEDED')", (document_id, version_id)).fetchall()]
    for old_id in old_ids:
        conn.execute("DELETE FROM document_chunks WHERE document_version_id = %s", (old_id,))
        conn.execute(
            "UPDATE document_versions SET version_status = 'ARCHIVED', archived_at = now(), "
            "superseded_by_document_version = %s WHERE id = %s", (version_id, old_id))
    conn.execute("UPDATE document_versions SET version_status = 'ACTIVE', indexed_at = now() WHERE id = %s",
                 (version_id,))
    conn.execute("UPDATE documents SET active_version_id = %s WHERE id = %s", (version_id, document_id))
    return old_ids


def save_test_results(conn, job_id: int, version_id: int, results: list) -> None:
    conn.execute("DELETE FROM ingestion_test_results WHERE job_id = %s", (job_id,))
    for name, passed, details in results:
        conn.execute(
            "INSERT INTO ingestion_test_results (job_id, document_version_id, test_name, passed, details) "
            "VALUES (%s, %s, %s, %s, %s)", (job_id, version_id, name, passed, Jsonb(details or {})))
