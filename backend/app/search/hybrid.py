"""Hybrid search: dense and lexical search run at the same time, then are merged with Reciprocal Rank Fusion."""
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

from app.db.connection import db
from app.search.config import DEFAULT_CANDIDATES, MAX_CANDIDATES
from app.search.dense import dense_search
from app.search.filters import SearchFilters
from app.search.fusion import reciprocal_rank_fusion
from app.search.query_embedder import embed_query
from app.search.sparse import sparse_search


def candidate_count(top_k: int, candidates: Optional[int]) -> int:
    """How many hits each search contributes: enough that fusion has something to work with."""
    return min(MAX_CANDIDATES, max(top_k, candidates or DEFAULT_CANDIDATES))


def _dense_branch(query: str, filters: Optional[SearchFilters], count: int) -> List[dict]:
    vector = embed_query(query)
    with db() as conn:  # its own connection: the two searches run side by side
        return dense_search(conn, vector, filters, count)


def _sparse_branch(query: str, filters: Optional[SearchFilters], count: int, mode: str) -> List[dict]:
    with db() as conn:
        return sparse_search(conn, query, filters, count, mode)


def hybrid_search(query: str, filters: Optional[SearchFilters], top_k: int, candidates: Optional[int] = None,
                  mode: str = "any") -> List[dict]:
    """Same filters on both searches, results merged by chunk id. Each hit carries both ranks, both scores and `rrf_score`."""
    count = candidate_count(top_k, candidates)
    with ThreadPoolExecutor(max_workers=2) as pool:
        dense = pool.submit(_dense_branch, query, filters, count)
        sparse = pool.submit(_sparse_branch, query, filters, count, mode)
        dense_hits, sparse_hits = dense.result(), sparse.result()
    return reciprocal_rank_fusion(dense_hits, sparse_hits, top_k)
