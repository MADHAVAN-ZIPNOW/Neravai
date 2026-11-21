"""A6 step 5: full metrics. Every required counter and histogram exists, labels come only from closed sets (bounded cardinality), and no
metric ever holds question, document, quote, rewrite, entity or answer text."""
import json

from app.rag.generation.ollama_llm import LlmReply, LlmTimeout
from app.rag.metrics import RagMetrics
from app.rag.observability.registry import OTHER, Registry
from tests.a6_helpers import GOOD, SECRET_QUESTION, SECRET_QUOTE, SECRETS, FakeDb, ask, build, cache_config
from tests.rag_answer_helpers import FakeLlm, model_json

REQUIRED = ("rag_requests_total", "rag_responses_total", "rag_refusals_total", "rag_errors_total", "rag_timeouts_total",
            "rag_cache_lookups_total", "rag_cache_writes_total", "rag_cache_revalidation_failures_total", "rag_cache_invalidations_total",
            "rag_cache_entries", "rag_retrieval_calls_total", "rag_fusion_calls_total", "rag_refinement_rounds_total", "rag_feature_usage_total",
            "rag_rerank_total", "rag_tokens_total", "rag_citations_total", "rag_claims_total", "rag_grounding_failures_total",
            "rag_stage_duration_ms", "rag_request_duration_ms", "rag_llm_duration_ms", "rag_llm_cold_start_ms", "rag_llm_queue_wait_ms",
            "rag_prompt_tokens", "rag_output_tokens", "rag_evidence_tokens")
HIGH_CARDINALITY = {"user", "username", "trace_id", "request_id", "document_id", "chunk_id", "version_id", "question", "query"}


class ColdLlm(FakeLlm):
    def chat(self, messages, schema):
        reply = super().chat(messages, schema)
        return LlmReply(text=reply.text, model=reply.model, prompt_tokens=reply.prompt_tokens, output_tokens=reply.output_tokens,
                        latency_ms=45_000.0, load_ms=41_000.0)


def busy_service(metrics, llm=None, config=None, db=None):
    return build(db or FakeDb(), llm=llm, config=config, metrics=metrics)


def value(metrics, name, **labels):
    return metrics.registry.value(name, **labels)


def test_every_required_metric_exists_with_only_bounded_safe_labels():
    metrics = RagMetrics()
    families = metrics.registry.families
    assert set(REQUIRED) <= set(families)
    for family in families.values():
        assert not set(family.label_names) & HIGH_CARDINALITY, family.name
        assert family.max_series() <= 5000, family.name


def test_requests_answers_cache_hits_and_misses_are_counted():
    metrics = RagMetrics()
    svc = busy_service(metrics)
    ask(svc)
    ask(svc)
    assert value(metrics, "rag_requests_total", endpoint="answers", language="english", cache="miss") == 1
    assert value(metrics, "rag_requests_total", endpoint="answers", language="english", cache="hit") == 1
    assert value(metrics, "rag_responses_total", status="answered", model=svc.settings.llm_model, prompt_version="v1") == 2
    assert value(metrics, "rag_cache_lookups_total", cache="answer", outcome="miss") == 1
    assert value(metrics, "rag_cache_lookups_total", cache="answer", outcome="hit") == 1
    assert value(metrics, "rag_cache_writes_total", cache="answer", outcome="stored") == 1
    assert value(metrics, "rag_cache_writes_total", cache="query", outcome="stored") == 1
    assert value(metrics, "rag_cache_entries", cache="answer") == 1
    assert value(metrics, "rag_request_duration_ms", cache="hit") == 1 and value(metrics, "rag_request_duration_ms", cache="miss") == 1
    assert metrics.snapshot()["by_cache"] == {"miss": 1, "hit": 1} and metrics.registry.rejections == 0


def test_refusals_by_reason_and_category():
    metrics = RagMetrics()
    ask(busy_service(metrics, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources"))))
    ask(busy_service(metrics, FakeLlm(model_json(status="insufficient_evidence", reason="advice_not_permitted"))))
    ask(busy_service(metrics, FakeLlm(model_json([{"text": "x", "citations": [{"source_id": "S1", "quote": "not in any source text"}]}]))))
    assert value(metrics, "rag_refusals_total", reason="not_in_sources", category="insufficient") == 1
    assert value(metrics, "rag_refusals_total", reason="advice_not_permitted", category="insufficient") == 1
    assert value(metrics, "rag_refusals_total", reason="not_grounded", category="insufficient") == 1
    assert value(metrics, "rag_grounding_failures_total", kind="answer_refused") == 1
    assert value(metrics, "rag_grounding_failures_total", kind="claim_dropped") == 1 and metrics.registry.rejections == 0


def test_errors_timeouts_and_unavailable_answers():
    metrics = RagMetrics()
    result = ask(busy_service(metrics, FakeLlm(LlmTimeout("timeout"))))
    assert result.status == "unavailable"
    assert value(metrics, "rag_timeouts_total", component="llm") == 1
    assert value(metrics, "rag_responses_total", status="unavailable", model=result.model.model if result.model else "gemma3:4b-it-q4_K_M",
                 prompt_version="v1") == 1
    assert value(metrics, "rag_refusals_total", reason="generation_unavailable", category="unavailable") == 1
    svc = busy_service(metrics)

    def broken(*args):
        raise ConnectionError("down")
    svc.runner.stages[4].fuse = broken
    ask(svc, question="When was the Brontide writ petition filed?")
    assert value(metrics, "rag_errors_total", stage="fusion", kind="failure") == 1 and metrics.registry.rejections == 0


def test_latency_tokens_claims_citations_and_model_timings():
    metrics = RagMetrics()
    ask(busy_service(metrics, ColdLlm(GOOD)))
    assert value(metrics, "rag_tokens_total", kind="prompt") == 111 and value(metrics, "rag_tokens_total", kind="output") == 22
    assert value(metrics, "rag_tokens_total", kind="evidence") > 0 and value(metrics, "rag_prompt_tokens") == 1
    assert value(metrics, "rag_claims_total", outcome="kept") == 1 and value(metrics, "rag_citations_total", outcome="kept") == 1
    assert value(metrics, "rag_llm_cold_start_ms", model="gemma3:4b-it-q4_K_M") == 1 and value(metrics, "rag_llm_queue_wait_ms") == 1
    assert value(metrics, "rag_llm_duration_ms", model="gemma3:4b-it-q4_K_M") == 1
    assert value(metrics, "rag_stage_duration_ms", stage="generate", status="ok") == 1
    assert value(metrics, "rag_retrieval_calls_total") >= 1 and value(metrics, "rag_fusion_calls_total") == 1
    stages = json.dumps(metrics.snapshot()["metrics"]["rag_stage_duration_ms"])
    assert '"stage": "verify"' in stages and metrics.registry.rejections == 0


def test_feature_usage_counts_reranker_and_compression():
    metrics = RagMetrics()
    config = cache_config(ops={"cache_enabled": False}, rerank_enabled=True, quality={"rerank_model": "heuristic", "compression_enabled": True})
    ask(busy_service(metrics, config=config))
    assert value(metrics, "rag_rerank_total", outcome="ok") == 1 and value(metrics, "rag_feature_usage_total", feature="rerank") == 1
    assert metrics.registry.rejections == 0


def test_no_metric_holds_any_text_in_json_or_prometheus_form():
    metrics = RagMetrics()
    svc = busy_service(metrics)
    ask(svc)
    ask(svc)
    ask(busy_service(metrics, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources"))))
    dumped = json.dumps(metrics.snapshot()) + metrics.prometheus()
    for secret in SECRETS + (SECRET_QUESTION, SECRET_QUOTE):
        assert secret not in dumped
    assert metrics.registry.rejections == 0


def test_unknown_label_values_collapse_into_other_so_cardinality_cannot_grow():
    registry = Registry()
    registry.define("demo_total", "counter", "demo", {"status": ("answered", "insufficient")})
    for index in range(1000):
        registry.inc("demo_total", status=f"trace-{index}")
    registry.inc("demo_total", status=SECRET_QUESTION)
    registry.inc("demo_total", status="answered", user="asha")  # an undeclared label
    registry.inc("demo_total")  # a missing label
    assert registry.series_count() == 2 and registry.value("demo_total", status=OTHER) == 1002
    assert registry.rejections == 1003 and SECRET_QUESTION not in registry.prometheus()


def test_prometheus_text_has_help_type_and_histogram_buckets():
    metrics = RagMetrics()
    ask(busy_service(metrics))
    text = metrics.prometheus()
    assert "# TYPE rag_requests_total counter" in text and "# TYPE rag_request_duration_ms histogram" in text
    assert 'rag_request_duration_ms_bucket{cache="miss",le="+Inf"} 1' in text and "rag_metric_label_rejections_total 0" in text


def test_metrics_can_be_switched_off():
    metrics = RagMetrics()
    ask(busy_service(metrics, config=cache_config(ops={"metrics_enabled": False})))
    snap = metrics.snapshot()
    assert snap["enabled"] is False and snap["requests"] == 0 and metrics.registry.series_count() == 0
