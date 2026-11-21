"""Builds the multi-vector table. Run it by hand, it is not part of the ingestion pipeline:

    python -m app.search.multivector_index [--document-id N] [--kinds chunk,section,page,table] [--reindex]

chunk, section and page vectors are built inside the database from the chunk embeddings that already exist (no model
needed). Table vectors embed only the table rows of a chunk, so they use the embedding model. Safe to repeat: existing
vectors are kept, or replaced with --reindex.
"""
import argparse
import logging
from typing import List, Optional, Sequence

from app.db.connection import db
from app.search.multivector import KINDS
from app.search.rows import live_params
from app.search.vector_sql import vector_text

logger = logging.getLogger("multivector_index")
SCOPE = ("JOIN document_versions v ON v.id = c.document_version_id AND v.version_status = 'ACTIVE' "
         "WHERE c.embedding_model_version = %(tag)s AND c.embedding IS NOT NULL "
         "AND (%(document_id)s::bigint IS NULL OR c.document_id = %(document_id)s)")
INSERT_HEAD = ("INSERT INTO document_chunk_vectors (chunk_id, document_version_id, vector_kind, section_title, page_number, "
               "embedding, model_version) ")
CHUNK_SQL = (INSERT_HEAD + "SELECT c.id, c.document_version_id, 'chunk', NULL, NULL, c.embedding, %(tag)s::text "
             f"FROM document_chunks c {SCOPE} "
             "ON CONFLICT (chunk_id, vector_kind) WHERE vector_kind IN ('chunk', 'table') DO NOTHING")
# A section with one chunk would just repeat that chunk's vector, so only sections of two or more chunks get one.
SECTION_SQL = (INSERT_HEAD + "SELECT (array_agg(c.id ORDER BY c.chunk_index))[1], c.document_version_id, 'section', "
               "c.section_title, NULL, avg(c.embedding), %(tag)s::text "
               f"FROM document_chunks c {SCOPE} GROUP BY c.document_version_id, c.section_title HAVING count(*) > 1 "
               "ON CONFLICT (document_version_id, (coalesce(section_title, ''))) WHERE vector_kind = 'section' "
               "DO UPDATE SET embedding = EXCLUDED.embedding, chunk_id = EXCLUDED.chunk_id, model_version = EXCLUDED.model_version")
PAGE_SQL = (INSERT_HEAD + "SELECT (array_agg(c.id ORDER BY c.chunk_index))[1], c.document_version_id, 'page', NULL, p.page, "
            "avg(c.embedding), %(tag)s::text "
            f"FROM document_chunks c CROSS JOIN LATERAL generate_series(c.start_page, c.end_page) AS p(page) {SCOPE} "
            "GROUP BY c.document_version_id, p.page "
            "ON CONFLICT (document_version_id, page_number) WHERE vector_kind = 'page' "
            "DO UPDATE SET embedding = EXCLUDED.embedding, chunk_id = EXCLUDED.chunk_id, model_version = EXCLUDED.model_version")
SQL_BY_KIND = {"chunk": CHUNK_SQL, "section": SECTION_SQL, "page": PAGE_SQL}
TABLE_CHUNKS_SQL = (
    "SELECT c.id, c.document_version_id, c.section_title, c.content FROM document_chunks c "
    f"{SCOPE} AND (c.metadata->>'has_table')::boolean "
    "AND NOT EXISTS (SELECT 1 FROM document_chunk_vectors t WHERE t.chunk_id = c.id AND t.vector_kind = 'table') "
    "ORDER BY c.id")
TABLE_BATCH = 32


def table_rows_of(content: str) -> str:
    """Only the table rows of a chunk (the lines with at least two ' | ' separators), as ingestion writes them."""
    return "\n".join(line for line in content.splitlines() if line.count(" | ") >= 2)


def embed_table_texts(rows: List[dict]) -> list:
    from app.pipeline.embed_stage import embed_rows  # same model, cache and "passage:" prefix as ingestion

    return embed_rows([{"id": row["id"], "section_title": row["section_title"], "content": table_rows_of(row["content"])}
                       for row in rows])


def index_tables(tag_params: dict) -> int:
    with db() as conn:
        rows = [r for r in conn.execute(TABLE_CHUNKS_SQL, tag_params).fetchall() if table_rows_of(r["content"])]
    for start in range(0, len(rows), TABLE_BATCH):
        batch = rows[start:start + TABLE_BATCH]
        embedded = embed_table_texts(batch)
        with db() as conn:
            for row, (_chunk_id, vector) in zip(batch, embedded):
                conn.execute(INSERT_HEAD + "VALUES (%s, %s, 'table', %s, NULL, %s::vector, %s) "
                             "ON CONFLICT (chunk_id, vector_kind) WHERE vector_kind IN ('chunk', 'table') DO NOTHING",
                             (row["id"], row["document_version_id"], row["section_title"], vector_text(vector),
                              tag_params["tag"]))
    return len(rows)


def run(document_id: Optional[int], kinds: Sequence[str], reindex: bool) -> dict:
    params = {**live_params(), "document_id": document_id}
    counts = {}
    if reindex:
        with db() as conn:
            conn.execute("DELETE FROM document_chunk_vectors WHERE vector_kind = ANY(%s) AND (%s::bigint IS NULL OR "
                         "chunk_id IN (SELECT id FROM document_chunks WHERE document_id = %s))",
                         (list(kinds), document_id, document_id))
    for kind in kinds:
        if kind == "table":
            counts[kind] = index_tables(params)
        else:
            with db() as conn:
                counts[kind] = conn.execute(SQL_BY_KIND[kind], params).rowcount
        logger.info("multi-vector: %s -> %d vectors written", kind, counts[kind])
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Build multi-vector search vectors for live chunks.")
    parser.add_argument("--document-id", type=int, help="only this document")
    parser.add_argument("--kinds", default=",".join(KINDS), help="comma-separated: chunk,section,page,table")
    parser.add_argument("--reindex", action="store_true", help="delete and rebuild the chosen kinds")
    args = parser.parse_args()
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    unknown = [k for k in kinds if k not in KINDS]
    if unknown:
        parser.error(f"unknown kind(s): {', '.join(unknown)}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    print(run(args.document_id, kinds, args.reindex))


if __name__ == "__main__":
    main()
