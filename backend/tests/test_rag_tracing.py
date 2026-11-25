"""A6 step 4: full tracing. One trace per request, a span per stage and per important step, statuses for errors, timeouts, cache hits and
misses, refusals, citation removals and grounding drops, and never any question, document, quote or answer text."""
import json

from app.rag.generation.llm_types import LlmTimeout
from app.rag.models import SearchRun
from app.rag.observability.safe import clean
from app.rag.observability.tracing import STATUSES, Tracer, span
from tests.a6_helpers import GOOD, SECRET_QUESTION, SECRET_QUOTE, SECRETS, CaptureExporter, FakeDb, ask, build, cache_config
from tests.rag_answer_helpers import FakeLlm, claim, model_json

STAGE_SPANS = {f"rag.stage.{name}" for name in ("understand", "rewrite", "plan", "retrieve", "fusion", "diversity", "sufficiency", "refine",
                                                "rerank", "evidence_diversity", "expansion", "context", "generate", "verify")}
STEP_SPANS = {"rag.understand.language", "rag.understand.entities", "rag.understand.filters", "rag.search", "rag.context.token_budget",
              "rag.prompt.assemble", "rag.llm.queue_wait", "rag.llm.chat", "rag.verify.citation_extraction", "rag.verify.citation_validation",
              "rag.verify.grounding", "rag.verify.conflict_disclosure", "rag.verify.answer_construction", "rag.cache.lookup", "rag.cache.write"}


def traced(llm=None, db=None, config=None):
    exporter = CaptureExporter()
    return build(db or FakeDb(), llm=llm, config=config, exporter=exporter), exporter


def spans(trace, name):
    return [s for s in trace.spans if s.name == name]


def one(trace, name):
    found = spans(trace, name)
    assert len(found) == 1, (name, trace.names())
    return found[0]


def test_one_trace_per_request_with_a_span_for_every_stage_and_step():
    svc, exporter = traced()
    first, second = ask(svc), ask(svc)
    assert len(exporter.traces) == 2 and exporter.traces[0].trace_id == first.trace_id and exporter.traces[1].trace_id == second.trace_id
    trace = exporter.traces[0]
    assert trace.root().name == "rag.answer" and trace.root().parent_id is None
    assert STAGE_SPANS | STEP_SPANS <= set(trace.names())
    assert all(s.parent_id is not None for s in trace.spans[1:]) and len({s.span_id for s in trace.spans}) == len(trace.spans)
    generate = one(trace, "rag.stage.generate")
    assert one(trace, "rag.llm.chat").parent_id == generate.span_id
    assert trace.rejected == 0


def test_every_span_has_a_start_an_end_a_duration_and_a_known_status():
    svc, exporter = traced()
    ask(svc)
    for exported in exporter.traces[0].export()["spans"]:
        assert exported["duration_ms"] >= 0 and exported["status"] in STATUSES and exported["start_ms"] > 0


def test_the_model_span_carries_genai_attributes_and_token_counts():
    svc, exporter = traced()
    ask(svc)
    chat = one(exporter.traces[0], "rag.llm.chat").attributes
    assert chat["gen_ai.operation.name"] == "chat" and chat["gen_ai.request.model"] == svc.settings.claude_model
    assert chat["gen_ai.usage.input_tokens"] == 111 and chat["gen_ai.usage.output_tokens"] == 22 and chat["rag.llm.cold_start"] is False
    root = exporter.traces[0].root().attributes
    assert root["rag.answer.status"] == "answered" and root["rag.prompt.version"] == "v1" and root["rag.citations"] == 1
    assert root["rag.retrieval_calls"] >= 1 and len(root["rag.config.fingerprint"]) == 16


def test_cache_miss_write_and_hit_are_visible():
    svc, exporter = traced()
    ask(svc)
    ask(svc)
    miss, hit = exporter.traces
    assert {s.status for s in spans(miss, "rag.cache.lookup")} == {"cache_miss"} and spans(miss, "rag.cache.write")
    assert miss.root().attributes["rag.cache.outcome"] == "miss"
    assert one(hit, "rag.cache.lookup").status == "cache_hit" and one(hit, "rag.cache.revalidate").status == "success"
    assert hit.root().status == "cache_hit" and hit.root().attributes["rag.cache.outcome"] == "hit"
    assert not spans(hit, "rag.stage.generate")  # nothing was recomputed


def test_a_failed_revalidation_is_visible():
    db = FakeDb()
    svc, exporter = traced(db=db)
    ask(svc)
    frozen = db.fingerprint()
    db.fingerprint = lambda: frozen
    db.set(1, content="Something else entirely.")
    ask(svc)
    revalidate, = [s for s in spans(exporter.traces[1], "rag.cache.revalidate") if s.attributes["rag.cache.name"] == "answer"]
    assert revalidate.status == "failure" and revalidate.error_type == "quote"


def test_a_refusal_is_visible_on_the_request_span():
    svc, exporter = traced(llm=FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources")))
    ask(svc)
    root = exporter.traces[0].root().attributes
    assert root["rag.answer.status"] == "insufficient" and root["rag.refusal.reason"] == "not_in_sources"


def test_citation_removals_and_grounding_drops_are_visible():
    reply = model_json([claim("Unknown source claim.", ["S9"], SECRET_QUOTE), claim("Made up claim.", ["S1"], "this quote is nowhere in it"),
                        claim("The petition was filed on 14.02.2025.", ["S1"], SECRET_QUOTE)])
    svc, exporter = traced(llm=FakeLlm(reply), config=cache_config(ops={"cache_enabled": False}))
    ask(svc)
    trace = exporter.traces[0]
    assert one(trace, "rag.verify.citation_validation").attributes["rag.citations.removed"] == 1
    assert one(trace, "rag.verify.grounding").attributes["rag.grounding.dropped"] == 1
    assert trace.root().attributes["rag.claims.dropped"] == 2


def test_a_model_timeout_and_a_search_timeout_are_visible():
    svc, exporter = traced(llm=FakeLlm(LlmTimeout("timeout")))
    result = ask(svc)
    trace = exporter.traces[0]
    assert result.status == "unavailable" and one(trace, "rag.llm.chat").status == "timeout"
    assert one(trace, "rag.stage.generate").status == "timeout" and trace.root().status == "failure"
    db = FakeDb()
    original = db.run
    db.run = lambda plan, trace_id: original(plan, trace_id).model_copy(update={"runs": original(plan, trace_id).runs + (
        SearchRun(method="bm25", status="timeout", latency_ms=1200.0, error_type="TimeoutError"),), "degraded": True})
    svc, exporter = traced(db=db)
    ask(svc)
    timed = [s for s in spans(exporter.traces[0], "rag.search") if s.status == "timeout"]
    assert len(timed) == 1 and timed[0].attributes["rag.search.method"] == "bm25" and timed[0].duration_ms >= 1199


def test_a_failing_stage_is_recorded_and_the_trace_survives():
    db = FakeDb()
    db.fuse = None
    svc, exporter = traced(db=db)

    def broken_fuse(*args):
        raise ConnectionError("fusion database down")
    svc.runner.stages[4].fuse = broken_fuse
    result = ask(svc)
    trace = exporter.traces[0]
    fusion = one(trace, "rag.stage.fusion")
    assert result.status == "unavailable" and fusion.status == "failure" and fusion.error_type == "ConnectionError"
    assert not spans(trace, "rag.stage.verify")  # a required stage failed: nothing after it ran
    assert trace.root().status == "failure" and trace.root().end_ms is not None


def test_an_optional_stage_failure_is_a_failure_span_and_the_answer_still_comes():
    svc, exporter = traced()

    def broken(ctx):
        raise ValueError("rerank exploded")
    rerank = next(s for s in svc.runner.stages if s.name == "evidence_diversity")
    rerank.run = broken
    assert ask(svc).status == "answered"
    failed = one(exporter.traces[0], "rag.stage.evidence_diversity")
    assert failed.status == "failure" and failed.error_type == "ValueError" and failed.attributes["rag.stage.outcome"] == "degraded"


def test_no_question_document_quote_or_answer_text_reaches_a_trace(caplog):
    svc, exporter = traced()
    with caplog.at_level("INFO"):
        ask(svc)
        ask(svc)
    exported = json.dumps([t.export() for t in exporter.traces])
    for secret in SECRETS + (SECRET_QUESTION, SECRET_QUOTE):
        assert secret not in exported
    trace_lines = "\n".join(r.getMessage() for r in caplog.records if r.name == "rag.trace")
    assert all(t.rejected == 0 for t in exporter.traces) and not any(secret in trace_lines for secret in SECRETS)


def test_the_allow_list_refuses_text_unknown_keys_and_bad_span_names():
    kept, rejected = clean({"rag.answer.status": "answered", "rag.refusal.reason": SECRET_QUESTION, "question": "x", "rag.count.x": "7",
                            "rag.stage.detail": "lang=english type=factual", "enduser.id": "asha"})
    assert kept == {"rag.answer.status": "answered", "rag.stage.detail": "lang=english type=factual", "enduser.id": "asha"} and rejected == 3
    exporter = CaptureExporter()
    with Tracer(True, [exporter]).request("t1"):
        with span("When did Zephyrine file?") as bad:
            bad.set(rag__answer__status="answered")
    assert exporter.traces[0].rejected == 1 and "Zephyrine" not in json.dumps(exporter.traces[0].export())


def test_tracing_can_be_switched_off_and_then_nothing_is_exported():
    exporter = CaptureExporter()
    svc = build(FakeDb(), config=cache_config(ops={"tracing_enabled": False}))
    svc.tracer.exporters.append(exporter)
    assert ask(svc).status == "answered" and exporter.traces == []
    assert GOOD
