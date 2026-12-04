"""POST /api/search/results/fuse: fuse the ranked lists of several searches (and query variations) into one list."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.db.connection import db
from app.search.access import scope_for_user
from app.search.fuse_schemas import FuseRequest, FuseResponse
from app.search.result_fusion.models import RawResult
from app.search.result_fusion.repository import PostgresFusionRepository
from app.search.result_fusion.service import FusionInputError, QueryVariation, ResultFusionService

router = APIRouter(prefix="/api/search", dependencies=[Depends(current_user)], tags=["search"])


def to_variations(request: FuseRequest) -> list:
    now = datetime.now(timezone.utc)
    return [QueryVariation(variation.query_id, [
        RawResult(query_id=variation.query_id, search_method=item.search_method, rank=item.rank, raw_score=item.raw_score,
                  retrieved_at=variation.retrieved_at or now, chunk_id=item.chunk_id, vector_id=item.vector_id)
        for item in variation.results]) for variation in request.query_variations]


@router.post("/results/fuse", response_model=FuseResponse,
        summary="Fuse ranked search results",
        description="Normalises, deduplicates, RRF-fuses, enforces access and selects the results of several searches and query variations into one list. Only what this user may see is ever returned. Any signed-in user may call it; answers 422 if the fusion input is invalid and 401 if not signed in.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid fusion input"}})
def fuse_results(request: FuseRequest, user: dict = Depends(current_user)) -> FuseResponse:
    """Normalise, deduplicate, RRF-fuse, enforce access and select. Only what this user may see is ever returned."""
    filters = request.filters.to_filters(scope_for_user(user))
    try:
        with db() as conn:
            outcome = ResultFusionService(PostgresFusionRepository(conn)).fuse(
                to_variations(request), request.top_k, filters, request.enable_near_duplicate_suppression)
    except FusionInputError as error:
        raise HTTPException(422, str(error))
    return FuseResponse(results=outcome.results, total_unique_chunks=outcome.total_unique_chunks,
                        total_input_results=outcome.total_input_results, duplicate_groups=outcome.duplicate_groups,
                        suppressed_duplicates=outcome.suppressed_duplicates, trace_id=outcome.trace_id, stats=outcome.stats)
