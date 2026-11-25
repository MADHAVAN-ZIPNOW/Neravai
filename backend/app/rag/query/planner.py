"""The retrieval plan built from query intelligence.

Query q0 is always the original question, unchanged. Extra queries (a rewrite, multi-query suggestions, refinement queries) are added after it,
deduplicated and cut to the retrieval-call budget. Every query of the plan runs every planned method with the SAME filters: the caller's
filters and AccessScope on all searches, and on the metadata-filtered searches the extracted filters merged UNDER them (merge_filters: the
caller wins and the AccessScope is never replaced). validate_plan refuses any plan without an access scope.
"""
from typing import List, Optional, Sequence

from app.rag.models import PlannedQuery, RagContext, RetrievalPlan
from app.rag.retrieval.planner import PlanError, SimplePlanner, has_metadata_filters, merge_filters, validate_plan, kg_on
from app.rag.settings import RagSettings
from app.search.filters import SearchFilters


def unique_queries(texts: Sequence[str]) -> List[str]:
    seen, kept = set(), []
    for text in texts:
        key = " ".join(text.split()).casefold()
        if key and key not in seen:
            seen.add(key)
            kept.append(text)
    return kept


class QueryPlanner:
    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def metadata_filters(self, ctx: RagContext, hard: SearchFilters) -> Optional[SearchFilters]:
        extracted = ctx.analysis.filters if ctx.analysis else None
        return merge_filters(hard, extracted) if has_metadata_filters(extracted) else None

    def plan(self, ctx: RagContext, extra: Sequence[str] = (), prefix: str = "q") -> RetrievalPlan:
        """`extra` are refinement queries; `prefix` keeps their ids apart from the first round's."""
        hard = ctx.request.filters.to_filters(ctx.scope.access)
        metadata = self.metadata_filters(ctx, hard)
        methods = tuple(m for m in self.settings.search_plan if SimplePlanner.available(m, metadata))
        if not methods:
            raise PlanError("no search method is available for this request")
        configured = len(methods)                       # the retrieval-call budget below is shared out over the CONFIGURED methods only
        if kg_on() and "kg" not in methods:
            methods += ("kg",)                          # the knowledge graph: a secondary list, added only when KG_ENABLED=1 (OFF changes nothing)
        analysis = ctx.analysis
        texts = [ctx.request.question] if prefix == "q" else []
        if analysis and prefix == "q":
            texts += ([analysis.rewrite] if analysis.rewrite else []) + list(analysis.extra_queries)
        texts = unique_queries(texts + list(extra))
        room = (self.settings.query.max_retrieval_calls - ctx.usage.retrieval_calls) // configured
        texts = texts[:max(0, room)]
        if not texts:
            raise PlanError("the retrieval-call budget is spent")
        queries = tuple(PlannedQuery(query_id=f"{prefix}{i}", text=t) for i, t in enumerate(texts))
        plan = RetrievalPlan(queries=queries, methods=methods, top_k=self.settings.search_top_k, hard_filters=hard, metadata_filters=metadata)
        validate_plan(plan)
        return plan
