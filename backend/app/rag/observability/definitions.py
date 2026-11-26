"""Every RAG metric and the closed set of values each of its labels may take. Names follow Prometheus conventions (`_total` counters,
`_ms` histograms in milliseconds). Labels are only: status, refusal reason, language, cache and cache outcome, stage, feature, component,
model name, prompt version and endpoint. Never a user, document, chunk or trace id, never text.
"""
from typing import Iterable

from app.rag.observability.registry import MS_BUCKETS, TOKEN_BUCKETS, Registry
from app.rag.refusals import REFUSALS
from app.rag.response_models import RagAnswer

STATUSES = tuple(RagAnswer.model_fields["status"].annotation.__args__)
REFUSAL_REASONS = tuple(REFUSALS) + ("unavailable",)
REFUSAL_CATEGORIES = ("insufficient", "needs_clarification", "unavailable", "no_matching_version", "evidence_ready")
LANGUAGES = ("english", "tamil", "mixed", "unknown")
REQUEST_CACHE = ("hit", "miss", "bypass", "off", "error")
CACHES = ("query", "answer")
LOOKUP_OUTCOMES = ("hit", "miss", "bypass", "error", "revalidation_failed")
WRITE_OUTCOMES = ("stored", "skipped", "error")
REVALIDATION_REASONS = ("contract", "unreadable", "status", "not_live_or_not_authorized", "chunk_changed", "quote", "source_link",
                        "confidence", "database_error", "live_state")
INVALIDATION_TRIGGERS = ("explicit", "live_state_changed", "revalidation_failed", "documents", "versions", "permissions_changed", "start_fresh", "graph_changed")
STAGE_STATUSES = ("ok", "skipped", "degraded", "failed", "not_run")
DEFAULT_STAGES = ("understand", "rewrite", "plan", "retrieve", "fusion", "diversity", "sufficiency", "refine", "rerank", "evidence_diversity",
                  "expansion", "context", "generate", "verify")
ERROR_KINDS = ("timeout", "failure")
TIMEOUT_COMPONENTS = ("search", "llm", "rerank", "query_model", "stage")
FEATURES = ("multi_query", "decomposition", "rerank", "expansion", "compression", "table_context", "query_model", "refinement")
RERANK_OUTCOMES = ("ok", "fallback", "failure")
TOKEN_KINDS = ("prompt", "output", "evidence", "query_model")
CITATION_OUTCOMES = ("kept", "removed")
CLAIM_OUTCOMES = ("proposed", "kept", "dropped")
GROUNDING_KINDS = ("claim_dropped", "answer_refused")
ENDPOINTS = ("answers",)


def define_all(registry: Registry, models: Iterable[str] = (), prompt_versions: Iterable[str] = (), stages: Iterable[str] = DEFAULT_STAGES) -> None:
    models, versions, stages = tuple(models), tuple(prompt_versions), tuple(stages)
    c, h, g = "counter", "histogram", "gauge"
    for name, kind, help_text, labels, buckets in (
        ("rag_requests_total", c, "answer requests", {"endpoint": ENDPOINTS, "language": LANGUAGES, "cache": REQUEST_CACHE}, ()),
        ("rag_responses_total", c, "responses by status", {"status": STATUSES, "model": models, "prompt_version": versions}, ()),
        ("rag_refusals_total", c, "refusals by reason and category", {"reason": REFUSAL_REASONS, "category": REFUSAL_CATEGORIES}, ()),
        ("rag_errors_total", c, "stage failures", {"stage": stages, "kind": ERROR_KINDS}, ()),
        ("rag_timeouts_total", c, "timeouts by component", {"component": TIMEOUT_COMPONENTS}, ()),
        ("rag_cache_lookups_total", c, "cache lookups", {"cache": CACHES, "outcome": LOOKUP_OUTCOMES}, ()),
        ("rag_cache_writes_total", c, "cache writes", {"cache": CACHES, "outcome": WRITE_OUTCOMES}, ()),
        ("rag_cache_revalidation_failures_total", c, "cached entries refused on read", {"cache": CACHES, "reason": REVALIDATION_REASONS}, ()),
        ("rag_cache_invalidations_total", c, "cache entries invalidated", {"cache": CACHES, "trigger": INVALIDATION_TRIGGERS}, ()),
        ("rag_cache_entries", g, "entries held now", {"cache": CACHES}, ()),
        ("rag_retrieval_calls_total", c, "search calls (attempts)", {}, ()),
        ("rag_fusion_calls_total", c, "fusion runs", {}, ()),
        ("rag_refinement_rounds_total", c, "refinement rounds", {}, ()),
        ("rag_feature_usage_total", c, "requests that used a feature", {"feature": FEATURES}, ()),
        ("rag_rerank_total", c, "reranker outcomes", {"outcome": RERANK_OUTCOMES}, ()),
        ("rag_tokens_total", c, "tokens", {"kind": TOKEN_KINDS}, ()),
        ("rag_citations_total", c, "citations kept or removed by the checks", {"outcome": CITATION_OUTCOMES}, ()),
        ("rag_claims_total", c, "model claims", {"outcome": CLAIM_OUTCOMES}, ()),
        ("rag_grounding_failures_total", c, "claims dropped or answers refused by citation and grounding checks", {"kind": GROUNDING_KINDS}, ()),
        ("rag_stage_duration_ms", h, "stage latency", {"stage": stages, "status": STAGE_STATUSES}, MS_BUCKETS),
        ("rag_request_duration_ms", h, "end-to-end latency", {"cache": REQUEST_CACHE}, MS_BUCKETS),
        ("rag_llm_duration_ms", h, "answer model latency", {"model": models}, MS_BUCKETS),
        ("rag_llm_cold_start_ms", h, "model load time when the model was not in memory", {"model": models}, MS_BUCKETS),
        ("rag_llm_queue_wait_ms", h, "time waiting for the model gate", {}, MS_BUCKETS),
        ("rag_prompt_tokens", h, "prompt tokens per answer", {}, TOKEN_BUCKETS),
        ("rag_output_tokens", h, "output tokens per answer", {}, TOKEN_BUCKETS),
        ("rag_evidence_tokens", h, "evidence tokens per answer", {}, TOKEN_BUCKETS),
    ):
        registry.define(name, kind, help_text, labels, buckets)
