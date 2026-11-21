"""The ordered stage pipeline. Every later layer (query analysis, reranking, context, generation, verification) is a Stage added to the list.

A stage has a name, a `required` flag, `enabled(settings)` (its feature flag) and `run(ctx) -> ctx`. The runner:
- skips a disabled stage (trace "skipped: disabled"), which is each stage's safe "off" behaviour;
- stops with PipelineError when a *required* stage fails (retrieval cannot be skipped);
- marks the context degraded and carries on when an *optional* stage fails;
- ends cleanly when a stage sets `stop_reason` (for example "unavailable"); the remaining stages are traced as "not_run".
Trace events hold stage names, timings, counts and error type names only: never question, answer or chunk text.
"""
import logging
import time
from typing import Callable, Optional, Protocol, Sequence

from app.rag.models import RagContext, TraceEvent
from app.rag.observability.tracing import record_span, span, status_for_error
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.pipeline")


class Stage(Protocol):
    name: str
    required: bool

    def enabled(self, settings: RagSettings) -> bool: ...

    def run(self, ctx: RagContext) -> RagContext: ...


class TelemetrySink(Protocol):
    """Where trace events go. Logging now; metrics and stored traces (Phase E) plug in here without touching the runner."""

    def emit(self, ctx: RagContext, event: TraceEvent) -> None: ...


class LoggingSink:
    def emit(self, ctx: RagContext, event: TraceEvent) -> None:
        logger.info("rag.stage trace=%s stage=%s status=%s latency_ms=%.1f detail=%s counts=%s",
                    ctx.trace_id, event.stage, event.status, event.latency_ms, event.detail, event.counts)


class PipelineError(Exception):
    """A required stage failed. `context` holds everything gathered so far, trace included."""

    def __init__(self, stage: str, error_type: str, context: RagContext) -> None:
        super().__init__(f"required stage {stage} failed: {error_type}")
        self.stage, self.error_type, self.context = stage, error_type, context


def counts_of(ctx: RagContext) -> dict:
    failed = sum(1 for run in ctx.searches if run.status in ("timeout", "error", "circuit_open"))
    counts = {"candidates": len(ctx.candidates), "dropped": len(ctx.dropped), "searches": len(ctx.searches), "searches_failed": failed}
    if ctx.analysis:
        counts.update(entities=len(ctx.analysis.entities), filters_applied=len(ctx.analysis.filters_applied))
    if ctx.plan:
        counts.update(queries=len(ctx.plan.queries), retrieval_calls=ctx.usage.retrieval_calls)
    if ctx.evidence:
        counts.update(sources=len(ctx.evidence.items), evidence_tokens=ctx.evidence.evidence_tokens, budget_tokens=ctx.evidence.budget_tokens,
                      dropped_for_budget=ctx.evidence.dropped_for_budget)
    if ctx.generation:
        counts.update(prompt_tokens=ctx.generation.prompt_tokens, output_tokens=ctx.generation.output_tokens)
    if ctx.answer and ctx.answer.grounding:
        grounding = ctx.answer.grounding
        counts.update(claims_proposed=grounding.claims_proposed, claims_kept=grounding.claims_kept, citations_removed=grounding.citations_removed)
    return counts


class StageRunner:
    def __init__(self, stages: Sequence[Stage], settings: RagSettings, clock: Callable[[], float] = time.perf_counter,
                 sink: Optional[TelemetrySink] = None) -> None:
        names = [s.name for s in stages]
        if len(set(names)) != len(names):
            raise ValueError("stage names must be unique")
        self.stages, self.settings, self.clock = list(stages), settings, clock
        self.sink = sink or LoggingSink()

    def record(self, ctx: RagContext, event: TraceEvent) -> RagContext:
        self.sink.emit(ctx, event)
        return ctx.but(trace=ctx.trace + (event,))

    def run(self, ctx: RagContext) -> RagContext:
        for position, stage in enumerate(self.stages):
            if ctx.stop_reason:
                for later in self.stages[position:]:
                    record_span(f"rag.stage.{later.name}", 0.0, "skipped", rag__stage=later.name, rag__stage__outcome="not_run",
                                rag__stop_reason=ctx.stop_reason)
                    ctx = self.record(ctx, TraceEvent(stage=later.name, status="not_run", detail=ctx.stop_reason))
                return ctx
            if not stage.enabled(self.settings):
                record_span(f"rag.stage.{stage.name}", 0.0, "skipped", rag__stage=stage.name, rag__stage__outcome="disabled")
                ctx = self.record(ctx, TraceEvent(stage=stage.name, status="skipped", detail="disabled"))
                continue
            with span(f"rag.stage.{stage.name}", rag__stage=stage.name) as traced:
                ctx = self._run_one(stage, ctx, traced)
        return ctx

    def _run_one(self, stage: Stage, ctx: RagContext, traced) -> RagContext:
        started = self.clock()
        try:
            updated = stage.run(ctx)
        except Exception as error:  # noqa: BLE001 - the policy below decides what a failure means; only the type is kept
            elapsed = (self.clock() - started) * 1000
            kind = type(error).__name__
            traced.mark(status_for_error(kind), kind).set(rag__stage__outcome="failed" if stage.required else "degraded")
            if stage.required:
                failed = self.record(ctx, TraceEvent(stage=stage.name, status="failed", latency_ms=elapsed, detail=kind))
                raise PipelineError(stage.name, kind, failed) from error
            return self.record(ctx.degrade(f"{stage.name}:{kind}"), TraceEvent(stage=stage.name, status="degraded", latency_ms=elapsed, detail=kind))
        detail = stage.describe(updated) if hasattr(stage, "describe") else None  # a code string chosen by the stage, never text
        counts = counts_of(updated)
        new_reasons = updated.degraded_reasons[len(ctx.degraded_reasons):]
        timed_out = next((r for r in new_reasons if "timeout" in r.lower()), None)
        if timed_out:
            traced.mark("timeout", timed_out.split(":")[-1])
        elif new_reasons:
            traced.mark("failure", new_reasons[-1].split(":")[-1])
        traced.set_attributes({"rag.stage.outcome": "ok", "rag.stage.detail": detail, "rag.stop_reason": updated.stop_reason,
                               "rag.degraded": bool(new_reasons), **{f"rag.count.{k}": v for k, v in counts.items()}})
        return self.record(updated, TraceEvent(stage=stage.name, status="ok", latency_ms=(self.clock() - started) * 1000, detail=detail,
                                               counts=counts))
