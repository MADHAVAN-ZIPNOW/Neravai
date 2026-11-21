"""Fusion stage: the ranked lists of the four searches become one ranked list of candidates (RRF, exact and near-duplicate handling).

It uses the existing ResultFusionService unchanged. That service reloads every chunk from the database with the plan's hard filters and
checks it again for live version, live embedding tag and the user's AccessScope, so a chunk that is not allowed never becomes a candidate.
"""
from datetime import datetime, timezone
from typing import Callable, List, Optional, Sequence

from app.db.connection import db
from app.rag.models import Candidate, RagContext, RetrievalPlan
from app.rag.settings import RagSettings
from app.search.filters import SearchFilters
from app.search.result_fusion.models import RawResult
from app.search.result_fusion.repository import PostgresFusionRepository
from app.search.result_fusion.service import FusionOutcome, QueryVariation, ResultFusionService

Fuse = Callable[[Sequence[QueryVariation], int, SearchFilters], FusionOutcome]


def postgres_fuse(variations: Sequence[QueryVariation], top_k: int, filters: SearchFilters) -> FusionOutcome:
    with db() as conn:
        return ResultFusionService(PostgresFusionRepository(conn)).fuse(variations, top_k, filters)


def to_variations(lists: dict) -> List[QueryVariation]:
    now = datetime.now(timezone.utc)
    return [QueryVariation(query_id, [
        RawResult(query_id=query_id, search_method=method, rank=rank, raw_score=hit.get("score"), retrieved_at=now, chunk_id=hit["chunk_id"])
        for method, hits in by_method.items() for rank, hit in enumerate(hits, start=1)]) for query_id, by_method in lists.items()]


class FusionStage:
    name = "fusion"
    required = True

    def __init__(self, settings: RagSettings, fuse: Optional[Fuse] = None) -> None:
        self.settings, self.fuse = settings, fuse or postgres_fuse

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        plan: Optional[RetrievalPlan] = ctx.plan
        if plan is None or ctx.retrieval is None:
            raise ValueError("fusion ran before retrieval")
        outcome = self.fuse(to_variations(ctx.retrieval.lists), self.settings.search_top_k, plan.hard_filters)
        return ctx.but(candidates=tuple(Candidate.from_fusion(result) for result in outcome.results))
