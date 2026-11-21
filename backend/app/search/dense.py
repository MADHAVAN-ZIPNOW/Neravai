"""Dense vector search: cosine similarity between the question and document_chunks.embedding."""
from typing import List, Optional, Sequence

from app.search.filters import SearchFilters, build_filter_sql
from app.search.rows import ACTIVE_VERSION_JOIN, CHUNK_COLUMNS, LIVE_CHUNK, live_params, to_hit
from app.search.vector_sql import tune_hnsw, vector_text


def dense_search(conn, query_vector: Sequence[float], filters: Optional[SearchFilters], top_k: int) -> List[dict]:
    """Closest live chunks first. `score` is the cosine similarity (1 = identical direction).

    Filters are conditions of this query, not a pass over its results.
    """
    filter_sql, filter_params = build_filter_sql(filters)
    sql = (
        f"SELECT {CHUNK_COLUMNS}, 1 - (c.embedding <=> %(q)s::vector) AS score "
        f"FROM document_chunks c {ACTIVE_VERSION_JOIN} "
        f"WHERE {LIVE_CHUNK} AND c.embedding IS NOT NULL{filter_sql} "
        "ORDER BY c.embedding <=> %(q)s::vector LIMIT %(k)s"  # distance only: a second sort key stops the HNSW index being used
    )
    tune_hnsw(conn, top_k)
    rows = conn.execute(sql, {"q": vector_text(query_vector), "k": top_k, **live_params(), **filter_params}).fetchall()
    hits = [to_hit(row, score=float(row["score"])) for row in rows]
    return sorted(hits, key=lambda hit: (-hit["score"], hit["chunk_id"]))  # equal scores: lower chunk id first
