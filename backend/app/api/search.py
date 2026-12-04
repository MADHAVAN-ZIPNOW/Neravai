"""Search endpoints: dense, sparse, hybrid, and the optional ColBERT and multi-vector methods. Backend only.

Every search is limited to what the signed-in user may see (app/search/access.py), inside the SQL query.
"""
import time
from typing import Callable, List

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.db.connection import db
from app.search import config
from app.search.access import scope_for_user
from app.search.colbert import colbert_search, indexed_chunk_count
from app.search.colbert_encoder import get_encoder
from app.search.config import SearchConfigError
from app.search.dense import dense_search
from app.search.hybrid import hybrid_search
from app.search.multivector import KINDS, multivector_search
from app.search.query_embedder import embed_query
from app.search.schemas import HybridRequest, MultiVectorRequest, SearchRequest, SearchResponse, SparseRequest
from app.search.sparse import sparse_search

router = APIRouter(prefix="/api/search", dependencies=[Depends(current_user)], tags=["search"])


def respond(method: str, request: SearchRequest, run: Callable[[], List[dict]]) -> SearchResponse:
    started = time.monotonic()
    try:
        results = run()
    except SearchConfigError as error:
        raise HTTPException(404 if "not enabled" in str(error) else 409, str(error))
    return SearchResponse(method=method, query=request.query, top_k=request.top_k, count=len(results),
                          took_ms=int((time.monotonic() - started) * 1000), results=results)


@router.get("/methods",
        summary="List search methods",
        description="Lists which search methods exist (dense, sparse, hybrid, ColBERT, multi-vector), whether the optional ones are switched on, and how much they have indexed. Any signed-in user may call it; answers 401 if not signed in.",
        responses={"401": {"description": "Sign-in missing or invalid"}})
def search_methods() -> dict:
    """Which search methods exist, and whether the optional ones are switched on and how much they have indexed."""
    with db() as conn:
        colbert_chunks = indexed_chunk_count(conn)
        vectors = {row["vector_kind"]: row["n"] for row in conn.execute(
            "SELECT vector_kind, count(*) AS n FROM document_chunk_vectors GROUP BY vector_kind").fetchall()}
    return {
        "dense": {"enabled": True}, "sparse": {"enabled": True}, "hybrid": {"enabled": True},
        "colbert": {"enabled": config.colbert_enabled(), "indexed_chunks": colbert_chunks,
                    "model": config.colbert_model(), "dim": config.colbert_dim()},
        "multivector": {"enabled": config.multivector_enabled(), "kinds": list(KINDS), "indexed_vectors": vectors},
    }


@router.post("/dense", response_model=SearchResponse,
        summary="Run dense vector search",
        description="Embeds the query and runs a dense (vector) search limited to what the signed-in user may see. Any signed-in user may call it; inputs are the query, filters and top_k. Answers 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid request body"}})
def search_dense(request: SearchRequest, user: dict = Depends(current_user)) -> SearchResponse:
    def run() -> List[dict]:
        vector = embed_query(request.query)
        with db() as conn:
            return dense_search(conn, vector, request.filters.to_filters(scope_for_user(user)), request.top_k)
    return respond("dense", request, run)


@router.post("/sparse", response_model=SearchResponse,
        summary="Run sparse keyword search",
        description="Runs a sparse (keyword) search limited to what the signed-in user may see. Any signed-in user may call it; inputs are the query, filters, top_k and mode. Answers 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid request body"}})
def search_sparse(request: SparseRequest, user: dict = Depends(current_user)) -> SearchResponse:
    def run() -> List[dict]:
        with db() as conn:
            return sparse_search(conn, request.query, request.filters.to_filters(scope_for_user(user)),
                                 request.top_k, request.mode)
    return respond("sparse", request, run)


@router.post("/hybrid", response_model=SearchResponse,
        summary="Run hybrid search",
        description="Combines dense and sparse search over a candidate pool, limited to what the signed-in user may see. Any signed-in user may call it; inputs are the query, filters, top_k, candidates and mode. Answers 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid request body"}})
def search_hybrid(request: HybridRequest, user: dict = Depends(current_user)) -> SearchResponse:
    return respond("hybrid", request, lambda: hybrid_search(
        request.query, request.filters.to_filters(scope_for_user(user)), request.top_k, request.candidates, request.mode))


@router.post("/colbert", response_model=SearchResponse,
        summary="Run ColBERT search",
        description="Runs the optional ColBERT late-interaction search, limited to what the signed-in user may see. Any signed-in user may call it. Answers 404 if ColBERT search is not enabled (SEARCH_COLBERT_ENABLED), 409 for other search configuration errors, 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "ColBERT search is not enabled"}, "409": {"description": "Search configuration error"}, "422": {"description": "Invalid request body"}})
def search_colbert(request: SearchRequest, user: dict = Depends(current_user)) -> SearchResponse:
    def run() -> List[dict]:
        if not config.colbert_enabled():
            raise SearchConfigError("ColBERT search is not enabled (set SEARCH_COLBERT_ENABLED=true)")
        vectors = get_encoder().encode_query(request.query)
        with db() as conn:
            return colbert_search(conn, vectors, request.filters.to_filters(scope_for_user(user)), request.top_k)
    return respond("colbert", request, run)


@router.post("/multivector", response_model=SearchResponse,
        summary="Run multi-vector search",
        description="Runs the optional multi-vector search over the chosen vector kinds, limited to what the signed-in user may see. Any signed-in user may call it. Answers 404 if multi-vector search is not enabled (SEARCH_MULTIVECTOR_ENABLED), 409 for other search configuration errors, 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "Multi-vector search is not enabled"}, "409": {"description": "Search configuration error"}, "422": {"description": "Invalid request body"}})
def search_multivector(request: MultiVectorRequest, user: dict = Depends(current_user)) -> SearchResponse:
    def run() -> List[dict]:
        if not config.multivector_enabled():
            raise SearchConfigError("multi-vector search is not enabled (set SEARCH_MULTIVECTOR_ENABLED=true)")
        vector = embed_query(request.query)
        with db() as conn:
            return multivector_search(conn, vector, request.filters.to_filters(scope_for_user(user)),
                                      request.top_k, request.kinds)
    return respond("multivector", request, run)
