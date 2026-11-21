"""Pipeline stage: ONE bounded refinement round when the evidence is weak (RAG_REFINEMENT_ENABLED, off by default).

There is no loop: this stage runs once, and only if no round has been spent (usage.refinement_rounds < 1). Before retrieving it checks the
time budget (RAG_QI_MAX_QUERY_TIME_MS), and the planner enforces the retrieval-call budget (RAG_QI_MAX_RETRIEVAL_CALLS); model suggestions
have their own token budget (RAG_QI_MAX_LLM_TOKENS). It can add safe extra queries (the named identifiers alone, the content words, model
suggestions) and, when the first round found nothing relevant, broaden by dropping the EXTRACTED metadata filters. The caller's filters and
the AccessScope stay on every search (planner.py), and fusion re-checks live version and scope. If the evidence is still weak afterwards,
or any budget is spent, the A3 refusal is returned: never an answer from weak evidence.
"""
import time
from typing import List, Optional

from app.rag.models import RagContext, RetrievalResult
from app.rag.query.llm import QueryModel
from app.rag.query.planner import QueryPlanner
from app.rag.query.safety import accept_queries as accept
from app.rag.query.sufficiency_stage import PASSING, apply_assessment, can_refine, refusal_for
from app.rag.query.terms import content_terms
from app.rag.retrieval.planner import PlanError
from app.rag.settings import RagSettings

MAX_ROUNDS = 1  # hard limit, whatever the settings say


def merge(first: RetrievalResult, second: RetrievalResult) -> RetrievalResult:
    return RetrievalResult(lists={**first.lists, **second.lists}, runs=first.runs + second.runs, degraded=first.degraded or second.degraded,
                           failed_components=tuple(sorted(set(first.failed_components) | set(second.failed_components))),
                           unavailable=first.unavailable and second.unavailable, elapsed_ms=first.elapsed_ms + second.elapsed_ms)


class RefineStage:
    name = "refine"
    required = True  # fail closed

    def __init__(self, settings: RagSettings, planner: QueryPlanner, retrieve, fusion, diversity, model: Optional[QueryModel] = None,
                 clock=time.monotonic) -> None:
        self.settings, self.planner, self.retrieve, self.fusion, self.diversity = settings, planner, retrieve, fusion, diversity
        self.model, self.clock = model, clock

    def enabled(self, settings: RagSettings) -> bool:
        return settings.refinement_enabled and settings.query.sufficiency_enabled

    def run(self, ctx: RagContext) -> RagContext:
        if ctx.sufficiency is None or ctx.sufficiency.decision in PASSING:
            return ctx
        if not can_refine(ctx, self.settings) or ctx.usage.refinement_rounds >= MAX_ROUNDS or not self._time_left(ctx):
            return refusal_for(ctx.degrade("refine:budget"))
        ctx = ctx.but(usage=ctx.usage.model_copy(update={"refinement_rounds": ctx.usage.refinement_rounds + 1}))
        queries, ctx = self._queries(ctx)
        broaden = ctx.sufficiency.reason in ("no_evidence", "not_relevant") and ctx.analysis is not None and ctx.analysis.filters is not None
        if not queries and not broaden:
            return refusal_for(ctx)
        planning = ctx.but(analysis=ctx.analysis.model_copy(update={"filters": None})) if broaden else ctx
        try:
            plan = self.planner.plan(planning, extra=queries or [ctx.request.question], prefix="r")
        except PlanError:
            return refusal_for(ctx.degrade("refine:budget"))
        second = self.retrieve.run(planning.but(plan=plan))
        if second.retrieval.unavailable:
            return refusal_for(ctx.but(usage=second.usage).degrade("refine:retrieval_unavailable"))
        merged = merge(ctx.retrieval, second.retrieval)
        ctx = ctx.but(retrieval=merged, searches=merged.runs, usage=second.usage, degraded=second.degraded, degraded_reasons=second.degraded_reasons)
        ctx = apply_assessment(self.diversity.run(self.fusion.run(ctx)), self.settings)
        return ctx if ctx.sufficiency.decision in PASSING else refusal_for(ctx)

    def _time_left(self, ctx: RagContext) -> bool:
        elapsed_ms = (self.clock() - ctx.usage.started_at) * 1000 if ctx.usage.started_at else 0
        return elapsed_ms + self.settings.retrieval_deadline_ms <= self.settings.query.max_query_time_ms

    def _queries(self, ctx: RagContext):
        """Safe extra queries for the second round, each checked by safety.query_problem."""
        question, analysis = ctx.request.question, ctx.analysis
        candidates: List[str] = []
        if analysis is not None and analysis.required_identifiers:
            candidates.append(" ".join(analysis.required_identifiers))
        candidates.append(" ".join(content_terms(question)))
        if self.model is not None and analysis is not None:
            suggested, usage, _ = self.model.suggest(ctx, "multi_query", analysis.language, self.settings.query.multi_query_max)
            candidates += suggested
            ctx = ctx.but(usage=usage)
        searched = [q.text for q in ctx.plan.queries] if ctx.plan else []
        kept, _ = accept(question, candidates, False, searched)
        return kept[:self.settings.query.multi_query_max], ctx

    def describe(self, ctx: RagContext) -> str:
        s = ctx.sufficiency
        return f"rounds={ctx.usage.refinement_rounds} decision={s.decision if s else '-'} calls={ctx.usage.retrieval_calls}"
