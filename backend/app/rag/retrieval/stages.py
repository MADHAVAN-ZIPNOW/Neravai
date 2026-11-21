"""Pipeline stages for planning and retrieval. Both are required: without a plan or without retrieval there is nothing to answer from."""
from app.rag.models import EvidenceVerdict, RagContext
from app.rag.observability.annotate import trace_searches
from app.rag.retrieval.orchestrator import RetrievalOrchestrator
from app.rag.retrieval.planner import PlanError, Planner
from app.rag.settings import RagSettings


class PlanStage:
    name = "plan"
    required = True

    def __init__(self, planner: Planner) -> None:
        self.planner = planner

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        return ctx.but(plan=self.planner.plan(ctx))


class RetrievalStage:
    """Runs the plan. Failed searches mark the answer degraded and the rest carry on; if nothing could be retrieved at all the pipeline
    stops here with `stop_reason = "unavailable"` and an insufficient-evidence verdict: no later stage runs and no answer is made up."""
    name = "retrieve"
    required = True

    def __init__(self, orchestrator: RetrievalOrchestrator) -> None:
        self.orchestrator = orchestrator

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        if ctx.plan is None:
            raise PlanError("retrieval ran without a plan")
        result = self.orchestrator.run(ctx.plan, ctx.trace_id)
        trace_searches(result)  # one span per search run (A6), codes and counts only
        calls = ctx.usage.retrieval_calls + sum(run.attempts for run in result.runs)  # every attempt counts against the A4 budget
        updated = ctx.but(retrieval=result, searches=result.runs, usage=ctx.usage.model_copy(update={"retrieval_calls": calls}))
        for run in result.runs:
            if run.status in ("timeout", "error", "circuit_open"):
                updated = updated.degrade(f"retrieval:{run.method}:{run.status}")
        if result.unavailable:
            updated = updated.degrade("retrieval:unavailable").but(
                stop_reason="unavailable", verdict=EvidenceVerdict(verdict="insufficient", reasons=("retrieval_unavailable",)))
        return updated
