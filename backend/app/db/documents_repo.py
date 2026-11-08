from typing import Optional

from psycopg.types.json import Jsonb

PAGE_FIELDS = {
    "extraction_method", "ocr_confidence", "ocr_status", "layout_type", "text", "raw_blocks",
    "review_reason", "table_status", "ocr_dpi", "needs_ocr",
}
VERSION_FIELDS = {
    "storage_key", "text_hash", "alternate_of_version_id", "version_status", "page_count",
    "indexed_at", "archived_at", "source_path",
}


def find_version_by_hash(conn, file_hash: str) -> Optional[dict]:
    return conn.execute(
        "SELECT * FROM document_versions WHERE file_hash = %s", (file_hash,)
    ).fetchone()


def find_version_by_text_hash(conn, text_hash: str, exclude_version_id: int) -> Optional[dict]:
    return conn.execute(
        "SELECT * FROM document_versions WHERE text_hash = %s AND id <> %s "
        "AND version_status IN ('ACTIVE', 'SUPERSEDED') ORDER BY id LIMIT 1",
        (text_hash, exclude_version_id),
    ).fetchone()


def get_or_create_document(conn, logical_key: str, matter_name: Optional[str],
                           file_name: str, file_type: str) -> int:
    row = conn.execute(
        "INSERT INTO documents (logical_key, matter_name, file_name, file_type) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (logical_key) DO UPDATE "
        "SET file_name = EXCLUDED.file_name RETURNING id",
        (logical_key, matter_name, file_name, file_type),
    ).fetchone()
    return row["id"]


def create_version(conn, document_id: int, file_name: str, source_path: str, file_hash: str) -> int:
    number = conn.execute(
        "SELECT COALESCE(MAX(version_number), 0) + 1 AS n FROM document_versions WHERE document_id = %s",
        (document_id,),
    ).fetchone()["n"]
    row = conn.execute(
        "INSERT INTO document_versions (document_id, version_number, file_name, source_path, file_hash) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (document_id, number, file_name, source_path, file_hash),
    ).fetchone()
    return row["id"]


def get_version(conn, version_id: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM document_versions WHERE id = %s", (version_id,)).fetchone()


def get_latest_version_files(conn, document_id: int) -> Optional[dict]:
    """Stored file locations of the document's newest version."""
    return conn.execute(
        "SELECT v.id, v.file_name, v.storage_key, v.source_path FROM document_versions v "
        "WHERE v.document_id = %s ORDER BY v.id DESC LIMIT 1",
        (document_id,),
    ).fetchone()


def get_latest_normalized_pdf(conn, document_id: int) -> Optional[str]:
    """Path of the PDF rendition (original PDF, or the converted DOCX/image) used for the newest version."""
    row = conn.execute(
        "SELECT j.meta->>'normalized_pdf' AS path FROM ingestion_jobs j "
        "WHERE j.document_version_id = (SELECT max(id) FROM document_versions WHERE document_id = %s) "
        "ORDER BY j.id DESC LIMIT 1",
        (document_id,),
    ).fetchone()
    return row["path"] if row else None


def get_latest_page_text(conn, document_id: int, page_number: int) -> Optional[dict]:
    return conn.execute(
        "SELECT p.page_number, coalesce(p.text, '') AS text FROM document_pages p "
        "WHERE p.page_number = %s AND p.document_version_id = ("
        "SELECT max(id) FROM document_versions WHERE document_id = %s)",
        (page_number, document_id),
    ).fetchone()


def update_version(conn, version_id: int, **fields) -> None:
    unknown = set(fields) - VERSION_FIELDS
    if unknown:
        raise ValueError(f"unknown version fields: {unknown}")
    assignments = ", ".join(f"{name} = %s" for name in fields)
    conn.execute(f"UPDATE document_versions SET {assignments} WHERE id = %s", [*fields.values(), version_id])


def delete_derived(conn, version_id: int) -> None:
    """Clear pages/blocks. Chunks of a live (ACTIVE) version are kept searchable until the swap."""
    for table in ("document_blocks", "document_pages"):
        conn.execute(f"DELETE FROM {table} WHERE document_version_id = %s", (version_id,))
    conn.execute(
        "DELETE FROM document_chunks WHERE document_version_id = %s AND NOT EXISTS ("
        "SELECT 1 FROM document_versions v WHERE v.id = %s AND v.version_status = 'ACTIVE')",
        (version_id, version_id),
    )


def save_pages(conn, version_id: int, pages: list) -> None:
    for page in pages:
        conn.execute(
            "INSERT INTO document_pages (document_version_id, page_number, extraction_method, "
            "ocr_confidence, ocr_status, layout_type, text, raw_blocks, review_reason, needs_ocr) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (document_version_id, page_number) DO UPDATE SET "
            "extraction_method = EXCLUDED.extraction_method, text = EXCLUDED.text, "
            "raw_blocks = EXCLUDED.raw_blocks, needs_ocr = EXCLUDED.needs_ocr, "
            "review_reason = EXCLUDED.review_reason",
            (version_id, page["page_number"], page["extraction_method"], page.get("ocr_confidence"),
             page.get("ocr_status"), page.get("layout_type"), page.get("text"),
             Jsonb(page.get("raw_blocks") or {}), page.get("review_reason"),
             page.get("needs_ocr", False)),
        )


def load_pages(conn, version_id: int) -> list:
    return conn.execute(
        "SELECT * FROM document_pages WHERE document_version_id = %s ORDER BY page_number",
        (version_id,),
    ).fetchall()


def first_page_texts(conn, version_id: int, count: int = 2) -> list:
    """Text of the first pages that have any (where the heading, court, case number and parties are)."""
    rows = conn.execute(
        "SELECT text FROM document_pages WHERE document_version_id = %s AND coalesce(text, '') <> '' "
        "ORDER BY page_number LIMIT %s", (version_id, count)).fetchall()
    return [row["text"] for row in rows]


def count_pages_needing_ocr(conn, version_id: int) -> int:
    return conn.execute(
        "SELECT count(*) AS n FROM document_pages WHERE document_version_id = %s AND needs_ocr",
        (version_id,)).fetchone()["n"]


def update_page(conn, version_id: int, page_number: int, **fields) -> None:
    unknown = set(fields) - PAGE_FIELDS
    if unknown:
        raise ValueError(f"unknown page fields: {unknown}")
    assignments = ", ".join(f"{name} = %s" for name in fields)
    values = [Jsonb(v) if name == "raw_blocks" else v for name, v in fields.items()]
    conn.execute(
        f"UPDATE document_pages SET {assignments} WHERE document_version_id = %s AND page_number = %s",
        [*values, version_id, page_number],
    )


def replace_blocks(conn, version_id: int, blocks: list) -> None:
    conn.execute("DELETE FROM document_blocks WHERE document_version_id = %s", (version_id,))
    for index, block in enumerate(blocks):
        conn.execute(
            "INSERT INTO document_blocks (document_version_id, page_number, block_index, block_type, "
            "layout_type, section_title, section_kind, paragraph_number, group_index, text) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (version_id, block["page_number"], index, block["block_type"], block.get("layout_type"),
             block.get("section_title"), block.get("section_kind"), block.get("paragraph_number"),
             block.get("group_index"), block["text"]),
        )


def load_blocks(conn, version_id: int) -> list:
    return conn.execute(
        "SELECT * FROM document_blocks WHERE document_version_id = %s ORDER BY block_index",
        (version_id,),
    ).fetchall()
