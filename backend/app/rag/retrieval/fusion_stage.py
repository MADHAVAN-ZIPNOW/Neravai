"""Fusion stage: the ranked lists of the four searches become one ranked list of candidates (RRF, exact and near-duplicate handling).

It uses the existing ResultFusionService unchanged. That service reloads every chunk from the database with the plan's hard filters and
checks it again for live version, live embedding tag and the user's AccessScope, so a chunk that is not allowed never becomes a candidate.
"""
import dataclasses
from datetime import datetime, timezone
from typing import Callable, List, Optional, Sequence

from app.db.connection import db
from app.rag.models import Candidate, RagContext, RetrievalPlan
from app.rag.settings import RagSettings
from app.search.filters import SearchFilters
from app.search.result_fusion.models import RawResult
from app.search.result_fusion.repository import PostgresFusionRepository
from app.search.result_fusion.service import FusionOutcome, QueryVariation, ResultFusionService
from app.search.result_fusion.settings import FusionSettings

Fuse = Callable[[Sequence[QueryVariation], int, SearchFilters], FusionOutcome]


def kg_config():
    """The KG settings when KG_ENABLED=1, else None (also None when they cannot be read)."""
    from app.kg import settings as kg_settings
    try:
        config = kg_settings.load()
    except kg_settings.KgSettingsError:
        return None
    return config if config.enabled else None


def postgres_fuse(variations: Sequence[QueryVariation], top_k: int, filters: SearchFilters) -> FusionOutcome:
    settings = FusionSettings.from_env()
    config = kg_config()
    if config is not None:
        settings = dataclasses.replace(settings, method_weights={"kg": config.fusion_weight}, protect_top=config.protect_top)   # a fraction, and the top stays put
    with db() as conn:
        return ResultFusionService(PostgresFusionRepository(conn), settings).fuse(variations, top_k, filters)


def cap_kg_only(candidates: Sequence[Candidate], limit: int) -> List[Candidate]:
    """Chunks found ONLY by the graph are limited to `limit`; chunks dense or BM25 also found are never touched."""
    kept, kg_only = [], 0
    for candidate in candidates:
        if candidate.methods == ("kg",):
            kg_only += 1
            if kg_only > limit:
                continue
        kept.append(candidate)
    return kept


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
        candidates = [Candidate.from_fusion(result) for result in outcome.results]
        config = kg_config() if "kg" in plan.methods else None
        if config is not None:
            before = sum(1 for c in candidates if c.methods == ("kg",))
            candidates = cap_kg_only(candidates, config.max_kg_only_chunks)
            kept = sum(1 for c in candidates if c.methods == ("kg",))
            from app.kg import metrics as kg_metrics
            kg_metrics.record_fusion(kept, before - kept)
        return ctx.but(candidates=tuple(candidates))
