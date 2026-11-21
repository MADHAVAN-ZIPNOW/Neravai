"""Turns one finished request (its final context and answer) into metric observations. Reads counts, codes and flags only."""
from typing import Optional

from app.rag.models import RagAnswer, RagContext
from app.rag.observability.registry import Registry
from app.rag.refusals import REFUSALS

COLD_START_MS = 1000.0  # a model load longer than this means the model was not in memory
TIMEOUT_PREFIXES = (("retrieval:", "search"), ("generate:", "llm"), ("rerank:", "rerank"), ("rewrite:", "query_model"),
                    ("refine:", "query_model"), ("understand:", "query_model"))


def timeout_component(reason: str) -> Optional[str]:
    if "timeout" not in reason.lower():
        return None
    return next((component for prefix, component in TIMEOUT_PREFIXES if reason.startswith(prefix)), "stage")


def record_request(registry: Registry, ctx: RagContext, answer: RagAnswer, total_ms: float, cache: str, model: str, prompt_version: str,
                   sub_questions: int = 0) -> None:
    language = ctx.analysis.language if ctx.analysis else "unknown"
    registry.inc("rag_requests_total", endpoint="answers", language=language, cache=cache)
    registry.inc("rag_responses_total", status=answer.status, model=model, prompt_version=prompt_version)
    registry.observe("rag_request_duration_ms", total_ms, cache=cache)
    if answer.refusal is not None:
        code = ctx.stop_reason if ctx.stop_reason in REFUSALS or ctx.stop_reason == "unavailable" else "unexpected_error"
        registry.inc("rag_refusals_total", reason=code, category=answer.status)
    if sub_questions:
        registry.inc("rag_feature_usage_total", feature="decomposition")
    if cache == "hit":
        return  # nothing below ran: the stored answer was revalidated and returned
    _stages(registry, ctx)
    _features(registry, ctx)
    _generation(registry, ctx, model)
    _grounding(registry, ctx, answer)


def _stages(registry: Registry, ctx: RagContext) -> None:
    for event in ctx.trace:
        registry.observe("rag_stage_duration_ms", event.latency_ms, stage=event.stage, status=event.status)
        if event.status in ("failed", "degraded"):
            registry.inc("rag_errors_total", stage=event.stage, kind="timeout" if "timeout" in (event.detail or "").lower() else "failure")
        if event.stage == "fusion" and event.status == "ok":
            registry.inc("rag_fusion_calls_total")
        if event.stage == "rerank" and event.status != "skipped" and event.status != "not_run":
            fallback = event.detail and "fallback=" in event.detail and not event.detail.endswith("fallback=-")
            registry.inc("rag_rerank_total", outcome="failure" if event.status == "degraded" else "fallback" if fallback else "ok")
            registry.inc("rag_feature_usage_total", feature="rerank")
        if event.stage == "expansion" and event.status == "ok":
            registry.inc("rag_feature_usage_total", feature="expansion")
    for run in ctx.searches:
        if run.status == "timeout":
            registry.inc("rag_timeouts_total", component="search")
    for reason in ctx.degraded_reasons:
        component = timeout_component(reason)
        if component and component != "search":
            registry.inc("rag_timeouts_total", component=component)


def _features(registry: Registry, ctx: RagContext) -> None:
    usage, analysis = ctx.usage, ctx.analysis
    registry.inc("rag_retrieval_calls_total", usage.retrieval_calls)
    if usage.refinement_rounds:
        registry.inc("rag_refinement_rounds_total", usage.refinement_rounds)
        registry.inc("rag_fusion_calls_total", usage.refinement_rounds)
        registry.inc("rag_feature_usage_total", feature="refinement")
    if analysis is not None and analysis.extra_queries:
        registry.inc("rag_feature_usage_total", feature="multi_query")
    if usage.llm_tokens or (analysis is not None and analysis.rewrite_method == "model"):
        registry.inc("rag_feature_usage_total", feature="query_model")
        registry.inc("rag_tokens_total", usage.llm_tokens, kind="query_model")
    items = ctx.evidence.items if ctx.evidence else ()
    if any(item.compressed for item in items):
        registry.inc("rag_feature_usage_total", feature="compression")
    if any(item.table for item in items):
        registry.inc("rag_feature_usage_total", feature="table_context")
    if ctx.evidence:
        registry.inc("rag_tokens_total", ctx.evidence.evidence_tokens, kind="evidence")
        registry.observe("rag_evidence_tokens", ctx.evidence.evidence_tokens)


def _generation(registry: Registry, ctx: RagContext, model: str) -> None:
    generation = ctx.generation
    if generation is None:
        return
    registry.inc("rag_tokens_total", generation.prompt_tokens, kind="prompt")
    registry.inc("rag_tokens_total", generation.output_tokens, kind="output")
    registry.observe("rag_prompt_tokens", generation.prompt_tokens)
    registry.observe("rag_output_tokens", generation.output_tokens)
    registry.observe("rag_llm_duration_ms", generation.latency_ms, model=model)
    registry.observe("rag_llm_queue_wait_ms", generation.queue_ms)
    if generation.load_ms >= COLD_START_MS:
        registry.observe("rag_llm_cold_start_ms", generation.load_ms, model=model)


def _grounding(registry: Registry, ctx: RagContext, answer: RagAnswer) -> None:
    grounding = answer.grounding
    if grounding is not None:
        registry.inc("rag_claims_total", grounding.claims_proposed, outcome="proposed")
        registry.inc("rag_claims_total", grounding.claims_kept, outcome="kept")
        registry.inc("rag_claims_total", grounding.claims_dropped, outcome="dropped")
        registry.inc("rag_citations_total", grounding.citations_removed, outcome="removed")
        registry.inc("rag_grounding_failures_total", grounding.claims_dropped, kind="claim_dropped")
    registry.inc("rag_citations_total", len(answer.citations), outcome="kept")
    if ctx.stop_reason in ("not_grounded", "no_valid_citation"):
        registry.inc("rag_grounding_failures_total", kind="answer_refused")
