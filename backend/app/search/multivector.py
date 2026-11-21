"""Multi-vector search (optional, separate from dense search).

A chunk can be reached through several vectors, kept in document_chunk_vectors:
  chunk    the chunk's own embedding (a copy, so every kind lives in one index)
  section  the mean of the chunk embeddings of one section of a document
  page     the mean of the chunk embeddings that cover one page
  table    the embedding of just the table rows inside a chunk
Every vector row is anchored to one chunk, so the metadata filters apply to it like to any chunk. A section or page
hit is resolved to the chunk inside it that is closest to the question. A chunk found through several vectors is
returned once, with its best score and the score of each kind.
"""
from typing import List, Optional, Sequence

from app.search import config
from app.search.config import SearchConfigError
from app.search.filters import SearchFilters, build_filter_sql
from app.search.rows import ACTIVE_VERSION_JOIN, CHUNK_COLUMNS, LIVE_CHUNK, live_params, to_hit
from app.search.vector_sql import tune_hnsw, vector_text

KINDS = ("chunk", "section", "page", "table")
FETCH_FACTOR = 3  # vectors fetched per wanted result: several vectors can lead to the same chunk
MIN_FETCH = 60


def check_ready(conn, kinds: Sequence[str]) -> None:
    if not config.multivector_enabled():
        raise SearchConfigError("multi-vector search is not enabled (set SEARCH_MULTIVECTOR_ENABLED=true)")
    have = conn.execute("SELECT count(*) AS n FROM document_chunk_vectors WHERE vector_kind = ANY(%s)", (list(kinds),)).fetchone()["n"]
    if have == 0:
        raise SearchConfigError("no vectors are indexed for these kinds yet; run: python -m app.search.multivector_index")


def resolve_sql(kind: str, filter_sql_c2: str) -> str:
    """Hits of one section/page kind -> the closest chunk inside each (filters applied to that chunk too)."""
    inside = ("c2.section_title IS NOT DISTINCT FROM h.section_title" if kind == "section"
              else "h.page_number BETWEEN c2.start_page AND c2.end_page")
    return (
        f"SELECT h.vector_kind, h.sim, r.chunk_id FROM hits h CROSS JOIN LATERAL ("
        "  SELECT c2.id AS chunk_id FROM document_chunks c2 "
        f"  WHERE c2.document_version_id = h.document_version_id AND {inside} "
        "  AND c2.embedding_model_version = %(tag)s AND c2.embedding IS NOT NULL" + filter_sql_c2 +
        "  ORDER BY c2.embedding <=> %(q)s::vector, c2.id LIMIT 1) r "
        f"WHERE h.vector_kind = '{kind}'"
    )


def multivector_sql(filter_sql: str, filter_sql_c2: str) -> str:
    return (
        "WITH hits AS ("
        "  SELECT mv.chunk_id, mv.document_version_id, mv.vector_kind, mv.section_title, mv.page_number, "
        "         1 - (mv.embedding <=> %(q)s::vector) AS sim "
        f"  FROM document_chunk_vectors mv JOIN document_chunks c ON c.id = mv.chunk_id {ACTIVE_VERSION_JOIN} "
        f"  WHERE {LIVE_CHUNK} AND mv.vector_kind = ANY(%(kinds)s){filter_sql} "
        "  ORDER BY mv.embedding <=> %(q)s::vector LIMIT %(fetch)s), "
        "merged AS ("
        "  SELECT vector_kind, sim, chunk_id FROM hits WHERE vector_kind IN ('chunk', 'table') "
        f"  UNION ALL {resolve_sql('section', filter_sql_c2)} UNION ALL {resolve_sql('page', filter_sql_c2)}), "
        "per_kind AS (SELECT chunk_id, vector_kind, max(sim) AS sim FROM merged GROUP BY chunk_id, vector_kind), "
        "best AS (SELECT DISTINCT ON (chunk_id) chunk_id, vector_kind AS matched_kind, sim FROM per_kind "
        "         ORDER BY chunk_id, sim DESC), "
        "kind_scores AS (SELECT chunk_id, jsonb_object_agg(vector_kind, sim) AS scores FROM per_kind GROUP BY chunk_id) "
        f"SELECT {CHUNK_COLUMNS}, b.sim AS score, b.matched_kind, k.scores AS kind_scores "
        "FROM best b JOIN document_chunks c ON c.id = b.chunk_id JOIN kind_scores k ON k.chunk_id = b.chunk_id "
        "ORDER BY b.sim DESC, c.id LIMIT %(k)s"
    )


def multivector_search(conn, query_vector: Sequence[float], filters: Optional[SearchFilters], top_k: int,
                       kinds: Sequence[str] = KINDS) -> List[dict]:
    """Best chunks across the chosen vector kinds. `score` is the best cosine similarity, `matched_kind` which vector won."""
    kinds = [kind for kind in KINDS if kind in kinds]
    check_ready(conn, kinds)
    filter_sql, filter_params = build_filter_sql(filters)
    filter_sql_c2, _ = build_filter_sql(filters, alias="c2")
    fetch = max(MIN_FETCH, top_k * FETCH_FACTOR)
    tune_hnsw(conn, fetch)
    params = {"q": vector_text(query_vector), "kinds": kinds, "fetch": fetch, "k": top_k, **live_params(), **filter_params}
    rows = conn.execute(multivector_sql(filter_sql, filter_sql_c2), params).fetchall()
    return [to_hit(row, score=float(row["score"]), matched_kind=row["matched_kind"],
                   kind_scores={name: float(value) for name, value in row["kind_scores"].items()}) for row in rows]
