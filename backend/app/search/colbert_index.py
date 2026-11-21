"""Builds the ColBERT token vectors. Run it by hand, it is not part of the ingestion pipeline:

    python -m app.search.colbert_index [--document-id N] [--limit N] [--batch-size 8] [--reindex]

It indexes live chunks of active versions that have no token vectors yet (or whose text or model changed), a batch per
transaction, so it can be stopped and started again at any time. Cost to expect: about one row per token, so a
450-token chunk is ~450 rows of COLBERT_DIM half-precision numbers; plan disk and time before running it on everything.
"""
import argparse
import logging
from typing import List, Optional

from app.db.connection import db
from app.search import config
from app.search.colbert import stored_dimension
from app.search.colbert_encoder import get_encoder
from app.search.rows import live_params
from app.search.vector_sql import vector_text

logger = logging.getLogger("colbert_index")

PENDING_SQL = (
    "SELECT c.id, c.content, c.content_hash FROM document_chunks c "
    "JOIN document_versions v ON v.id = c.document_version_id AND v.version_status = 'ACTIVE' "
    "LEFT JOIN document_chunk_colbert_status s ON s.chunk_id = c.id "
    "WHERE c.embedding_model_version = %(tag)s "
    "AND (%(reindex)s OR s.chunk_id IS NULL OR s.model <> %(model)s OR s.content_hash <> c.content_hash) "
    "AND (%(document_id)s::bigint IS NULL OR c.document_id = %(document_id)s) AND c.id > %(after_id)s "
    "ORDER BY c.id LIMIT %(limit)s"
)


def pending_chunks(conn, document_id: Optional[int], reindex: bool, limit: int, model: str, after_id: int = 0) -> List[dict]:
    """The next chunks to index, in id order, after `after_id` (so one run visits each chunk once)."""
    params = {**live_params(), "reindex": reindex, "model": model, "document_id": document_id, "limit": limit,
              "after_id": after_id}
    return conn.execute(PENDING_SQL, params).fetchall()


def store_chunk(conn, chunk: dict, vectors, model: str) -> None:
    """Replace one chunk's token vectors and mark it done, in the caller's transaction."""
    conn.execute("DELETE FROM document_chunk_token_embeddings WHERE chunk_id = %s", (chunk["id"],))
    with conn.cursor().copy("COPY document_chunk_token_embeddings (chunk_id, token_index, embedding) FROM STDIN") as copy:
        for index, vector in enumerate(vectors):
            copy.write_row((chunk["id"], index, vector_text(vector)))
    conn.execute(
        "INSERT INTO document_chunk_colbert_status (chunk_id, model, token_count, content_hash) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (chunk_id) DO UPDATE SET model = EXCLUDED.model, token_count = EXCLUDED.token_count, "
        "content_hash = EXCLUDED.content_hash, indexed_at = now()",
        (chunk["id"], model, len(vectors), chunk["content_hash"]))


def run(document_id: Optional[int], limit: int, batch_size: int, reindex: bool) -> int:
    encoder = get_encoder()
    with db() as conn:
        stored = stored_dimension(conn)
    if stored != encoder.dim:
        raise config.SearchConfigError(f"the table holds {stored}-dimension vectors but COLBERT_DIM is {encoder.dim}")
    done, after_id = 0, 0
    while done < limit:
        with db() as conn:
            batch = pending_chunks(conn, document_id, reindex, min(batch_size, limit - done), encoder.model_name, after_id)
        if not batch:
            break
        vectors = encoder.encode_documents([chunk["content"] for chunk in batch])
        with db() as conn:
            for chunk, chunk_vectors in zip(batch, vectors):
                store_chunk(conn, chunk, chunk_vectors, encoder.model_name)
        done, after_id = done + len(batch), batch[-1]["id"]
        logger.info("ColBERT: %d chunks indexed", done)
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Build ColBERT token vectors for live chunks.")
    parser.add_argument("--document-id", type=int, help="only this document")
    parser.add_argument("--limit", type=int, default=1_000_000, help="stop after this many chunks")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--reindex", action="store_true", help="redo chunks that are already indexed")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    print(f"indexed {run(args.document_id, args.limit, args.batch_size, args.reindex)} chunks")


if __name__ == "__main__":
    main()
