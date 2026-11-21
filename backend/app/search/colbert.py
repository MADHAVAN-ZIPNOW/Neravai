"""ColBERT-style late-interaction search (optional, separate from dense search).

MaxSim: for each question token take its best cosine match among a chunk's token vectors, then add those up.
It runs in two steps inside one SQL statement, both limited by the metadata filters:
  1. candidates: for every question token, the nearest stored token vectors (HNSW index) vote for their chunks;
     the most-voted chunks go on;
  2. scoring: the exact MaxSim of those candidate chunks.
"""
from typing import List, Optional

import numpy as np

from app.search import config
from app.search.config import SearchConfigError
from app.search.filters import SearchFilters, build_filter_sql
from app.search.rows import ACTIVE_VERSION_JOIN, CHUNK_COLUMNS, LIVE_CHUNK, live_params, to_hit
from app.search.vector_sql import array_text, tune_hnsw

TOKEN_TABLE = "document_chunk_token_embeddings"


def maxsim(query_vectors: np.ndarray, chunk_vectors: np.ndarray) -> float:
    """Reference MaxSim for unit vectors (the SQL computes the same number)."""
    return float((query_vectors @ chunk_vectors.T).max(axis=1).sum())


def stored_dimension(conn) -> int:
    row = conn.execute("SELECT atttypmod AS dim FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'embedding'",
                       (TOKEN_TABLE,)).fetchone()
    return int(row["dim"])


def indexed_chunk_count(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM document_chunk_colbert_status").fetchone()["n"]


def check_ready(conn, query_dim: int) -> None:
    if not config.colbert_enabled():
        raise SearchConfigError("ColBERT search is not enabled (set SEARCH_COLBERT_ENABLED=true)")
    stored = stored_dimension(conn)
    if stored != query_dim:
        raise SearchConfigError(f"token vectors in the database have {stored} dimensions but COLBERT_DIM is {query_dim}")
    if indexed_chunk_count(conn) == 0:
        raise SearchConfigError("no chunks are indexed for ColBERT yet; run: python -m app.search.colbert_index")


def colbert_sql(filter_sql: str) -> str:
    return (
        "WITH q AS (SELECT ord, vec FROM unnest(%(qv)s::halfvec[]) WITH ORDINALITY AS t(vec, ord)), "
        "cand AS ("
        "  SELECT hit.chunk_id FROM q CROSS JOIN LATERAL ("
        f"    SELECT t.chunk_id FROM {TOKEN_TABLE} t JOIN document_chunks c ON c.id = t.chunk_id {ACTIVE_VERSION_JOIN} "
        f"    WHERE {LIVE_CHUNK}{filter_sql} "
        "    ORDER BY t.embedding <=> q.vec LIMIT %(per_token)s) hit "
        "  GROUP BY hit.chunk_id ORDER BY count(*) DESC, hit.chunk_id LIMIT %(max_candidates)s), "
        "per_token AS ("
        f"  SELECT t.chunk_id, q.ord, max(1 - (t.embedding <=> q.vec)) AS sim FROM cand JOIN {TOKEN_TABLE} t "
        "  ON t.chunk_id = cand.chunk_id CROSS JOIN q GROUP BY t.chunk_id, q.ord), "
        "scored AS (SELECT chunk_id, sum(sim) AS maxsim FROM per_token GROUP BY chunk_id) "
        f"SELECT {CHUNK_COLUMNS}, s.maxsim AS score FROM scored s JOIN document_chunks c ON c.id = s.chunk_id "
        "ORDER BY s.maxsim DESC, c.id LIMIT %(k)s"
    )


def colbert_search(conn, query_vectors: np.ndarray, filters: Optional[SearchFilters], top_k: int) -> List[dict]:
    """Best MaxSim first. `score` is the sum over question tokens, `score_per_token` divides it by their number."""
    check_ready(conn, query_vectors.shape[1])
    filter_sql, filter_params = build_filter_sql(filters)
    per_token = config.colbert_hits_per_token()
    tune_hnsw(conn, per_token)
    params = {"qv": array_text(query_vectors), "per_token": per_token, "k": top_k, **live_params(), **filter_params,
              "max_candidates": max(top_k, config.colbert_max_candidates())}
    rows = conn.execute(colbert_sql(filter_sql), params).fetchall()
    count = len(query_vectors)
    return [to_hit(row, score=float(row["score"]), score_per_token=float(row["score"]) / count) for row in rows]
