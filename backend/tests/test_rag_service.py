"""The whole A3 answer path with a fake model and fake retrieval: answered, refused, unavailable, degraded, traced, measured, and never an
answer without a verified citation."""
import json
import logging

import pytest

from app.rag.metrics import RagMetrics
from app.rag.models import RagAnswer
from app.search.access import AccessScope
from tests.rag_answer_helpers import (GOOD_CLAIM, QUESTION, SOURCE_1, TAMIL_QUESTION, TWO_SOURCES, FakeLlm, FakeOrchestrator, Visibility, ask, candidate,
                                      claim, model_json, quote_from_prompt, scope, service, settings)

TWO_CLAIMS = [GOOD_CLAIM, claim("The matter was listed on 05.06.2024.", ["S2"], "listed before the Madras High Court on 05.06.2024")]
SECRET_QUESTION = "Is Rajan's confidential settlement of 99,999 valid?"


def answered(**kwargs):
    return service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM], confidence="high")), **kwargs)


# ---- answered ----

def test_a_supported_question_gets_an_answer_built_from_verified_claims_with_citations():
    result = ask(answered())
    assert result.status == "answered" and result.refusal is None
    assert result.answer == "The petition was filed on 12.03.2023. [1]"
    (citation,) = result.citations
    assert (citation.marker, citation.chunk_id, citation.document_id, citation.version, citation.page_start) == (1, 1, 1, 1, 1)
    assert citation.quotes == ["filed W.P. No. 1234 of 2024 on 12.03.2023"] and citation.source_url is None
    assert result.model.model == "fake-claude" and result.model.prompt_version == "v1" and result.model.prompt_tokens == 111
    assert result.grounding.model_dump() == {"claims_proposed": 1, "claims_kept": 1, "claims_dropped": 0, "citations_removed": 0}
    assert result.retrieval.methods_used == ["dense"] and result.retrieval.degraded is False


def test_the_model_sees_only_the_system_rules_then_the_question_and_sources_and_is_asked_for_the_schema():
    llm = FakeLlm(model_json([GOOD_CLAIM]))
    ask(service(TWO_SOURCES, llm))
    (messages, schema), = llm.calls
    assert [m["role"] for m in messages] == ["system", "user"]
    assert QUESTION not in messages[0]["content"] and SOURCE_1 not in messages[0]["content"]  # rules only: no question, no document text
    assert QUESTION in messages[1]["content"] and SOURCE_1 in messages[1]["content"]
    assert schema["properties"]["claims"]["items"]["properties"]["citations"]["items"]["properties"]["source_id"]["enum"] == ["S1", "S2"]


def test_confidence_is_capped_by_the_evidence_not_just_taken_from_the_model():
    one_document = ask(answered())
    assert one_document.confidence == "medium"  # the model said high, but one document is one source
    two_documents = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM, claim("The matter was listed on 05.06.2024.", ["S2"],
                                                                                   "listed before the Madras High Court on 05.06.2024")],
                                                                confidence="high"))))
    assert two_documents.confidence == "medium"  # the ceiling: no "high" until an entailment check exists
    unlocked = ask(service(TWO_SOURCES, FakeLlm(model_json(TWO_CLAIMS, confidence="high")), config=settings(max_confidence="high")))
    assert unlocked.confidence == "high" and [c.marker for c in unlocked.citations] == [1, 2]




def test_a_degraded_retrieval_lowers_confidence_and_is_reported():
    unlocked = settings(max_confidence="high")
    healthy = ask(service(TWO_SOURCES, FakeLlm(model_json(TWO_CLAIMS, confidence="high")), config=unlocked))
    degraded = ask(service(TWO_SOURCES, FakeLlm(model_json(TWO_CLAIMS, confidence="high")), config=unlocked, orchestrator=FakeOrchestrator(degraded=True)))
    assert healthy.confidence == "high" and not healthy.retrieval.degraded
    assert degraded.status == "answered" and degraded.retrieval.degraded and degraded.retrieval.failed_components == ["bm25"]
    assert degraded.confidence == "medium"  # two documents agree, but part of the search failed


def test_the_answer_object_has_the_documented_json_shape():
    body = json.loads(ask(answered()).model_dump_json())
    assert set(body) == {"answer", "status", "confidence", "partial", "citations", "retrieval", "verdict", "refusal", "grounding", "model", "trace_id", "opinion", "from_cache", "follow_up_questions"}
    assert set(body["citations"][0]) == {"marker", "chunk_id", "document_id", "version", "page_start", "page_end", "section", "quotes", "source_url", "found_by"}


# ---- refusals ----

def test_no_evidence_refuses_without_ever_calling_the_model():
    llm = FakeLlm(model_json([GOOD_CLAIM]))
    result = ask(service((), llm))
    assert result.status == "insufficient" and result.answer is None and result.citations == [] and result.refusal.reason
    assert result.verdict.reasons == ("no_evidence",) and llm.calls == []


def test_retrieval_unavailable_refuses_as_unavailable_without_calling_the_model():
    llm = FakeLlm(model_json([GOOD_CLAIM]))
    result = ask(service(TWO_SOURCES, llm, orchestrator=FakeOrchestrator(unavailable=True)))
    assert result.status == "unavailable" and result.answer is None and llm.calls == [] and result.retrieval.degraded


def test_when_the_model_says_the_sources_do_not_answer_the_pipeline_refuses():
    result = ask(service(TWO_SOURCES, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources", confidence="low"))))
    assert result.status == "insufficient" and result.answer is None and result.confidence == "insufficient"
    assert result.verdict.reasons == ("not_in_sources",)


@pytest.mark.parametrize("reason, status", [("question_unclear", "needs_clarification"), ("advice_not_permitted", "insufficient"),
                                            ("unsafe_request", "insufficient")])
def test_the_models_refusal_reasons_map_to_fixed_statuses(reason, status):
    result = ask(service(TWO_SOURCES, FakeLlm(model_json(status="insufficient_evidence", reason=reason, confidence="low"))))
    assert result.status == status and result.answer is None and result.verdict.reasons == (reason,)


def test_a_claim_that_cites_a_source_the_user_may_not_see_is_removed_and_with_no_other_citation_the_answer_is_refused():
    result = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), visibility=Visibility(hidden={1})))
    assert result.status == "insufficient" and result.answer is None and result.citations == []
    assert result.verdict.reasons == ("no_valid_citation",) and result.grounding.claims_dropped == 1


def test_a_claim_whose_quote_is_not_in_the_cited_source_is_refused_as_not_grounded():
    fabricated = claim("The court dismissed the petition.", ["S1"], "the petition was dismissed with costs of Rs. 5,000")
    result = ask(service(TWO_SOURCES, FakeLlm(model_json([fabricated]))))
    assert result.status == "insufficient" and result.answer is None and result.verdict.reasons == ("not_grounded",)


def test_an_invented_number_in_a_claim_is_refused():
    wrong_date = claim("The petition was filed on 12.03.2021.", ["S1"], "filed W.P. No. 1234 of 2024 on 12.03.2023")
    assert ask(service(TWO_SOURCES, FakeLlm(model_json([wrong_date])))).status == "insufficient"


def test_only_the_verified_claims_reach_the_answer_and_the_others_are_counted():
    fake = claim("The court awarded costs.", ["S2"], "the court awarded heavy costs to the petitioner")
    result = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM, fake]))))
    assert result.status == "answered" and "costs" not in result.answer and result.answer.endswith("[1]")
    assert (result.grounding.claims_proposed, result.grounding.claims_kept, result.grounding.claims_dropped) == (2, 1, 1)
    assert result.confidence == "medium"


def test_a_conflict_the_model_flags_is_reported_only_when_two_cited_sources_back_it():
    two = [GOOD_CLAIM, claim("The matter was listed on 05.06.2024.", ["S2"], "listed before the Madras High Court on 05.06.2024")]
    flagged = ask(service(TWO_SOURCES, FakeLlm(model_json(two, status="conflicting_evidence", conflicts=["S1", "S2"], confidence="high"))))
    assert flagged.status == "conflicting" and flagged.verdict.verdict == "conflicting" and flagged.confidence == "low"
    assert flagged.answer.splitlines()[-1] == "Note: the sources disagree on this point; see [1], [2]."
    unsupported = ask(service(TWO_SOURCES, FakeLlm(model_json(two[:1], status="conflicting_evidence", conflicts=["S1", "S2"]))))
    assert unsupported.status == "answered" and unsupported.confidence == "low" and "disagree" not in unsupported.answer


def test_a_partial_answer_from_the_model_is_marked_partial_and_low_confidence():
    result = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM], status="insufficient_evidence", reason="not_in_sources", confidence="high"))))
    assert result.status == "answered" and result.partial and result.confidence == "low"


def test_a_tamil_question_gets_a_tamil_refusal_and_a_mixed_question_gets_both_languages():
    refused = ask(service((), FakeLlm(model_json())), TAMIL_QUESTION)
    assert any("஀" <= ch <= "௿" for ch in refused.refusal.reason) and "No documents" not in refused.refusal.reason
    mixed = ask(service((), FakeLlm(model_json())), "WP 1234/2024 வழக்கில் court fee refund பற்றி என்ன?")
    assert "No documents" in mixed.refusal.reason and any("஀" <= ch <= "௿" for ch in mixed.refusal.reason)
    assert "No documents" in ask(service((), FakeLlm(model_json()))).refusal.reason


# ---- failures of the model and the system ----

@pytest.mark.parametrize("failure", [ConnectionError("down"), TimeoutError("slow")])
def test_a_model_that_cannot_be_reached_refuses_as_unavailable(failure):
    from app.rag.generation.llm_types import LlmTimeout, LlmUnavailable
    error = LlmTimeout("timeout") if isinstance(failure, TimeoutError) else LlmUnavailable("down")
    result = ask(service(TWO_SOURCES, FakeLlm(error)))
    assert result.status == "unavailable" and result.answer is None and result.retrieval.degraded


def test_a_reply_that_is_not_the_expected_json_refuses_and_never_becomes_an_answer():
    for bad in ("not json at all", json.dumps({"hello": "world"}), json.dumps({"status": "answered", "claims": "x"})):
        result = ask(service(TWO_SOURCES, FakeLlm(bad)))
        assert result.status == "unavailable" and result.answer is None


def test_an_unexpected_error_in_a_stage_becomes_a_refusal_not_a_crash():
    class Boom:
        def visible(self, chunks, scope):
            raise RuntimeError("database exploded with Rajan")
    result = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), visibility=Boom()))
    assert result.status == "unavailable" and result.answer is None and "Rajan" not in result.model_dump_json()


def test_a_missing_tokenizer_refuses_as_unavailable_and_never_estimates(tmp_path):
    from app.rag.service import RagService
    from app.rag.models import RagRequest
    from tests.rag_answer_helpers import fake_fuse, FakeOrchestrator
    llm = FakeLlm(model_json([GOOD_CLAIM]))
    svc = RagService(settings(tokenizer_path=str(tmp_path / "nothing-here")), llm=llm, orchestrator=FakeOrchestrator(), fuse=fake_fuse(TWO_SOURCES),
                     visibility=Visibility())
    result = svc.answer(RagRequest(question=QUESTION), scope())
    assert result.status == "unavailable" and result.answer is None and llm.calls == []


def test_the_model_breaker_opens_after_repeated_failures_and_then_the_model_is_not_called():
    from app.rag.generation.llm_types import LlmUnavailable
    llm = FakeLlm(LlmUnavailable("down"))
    svc = service(TWO_SOURCES, llm, config=settings(breaker_failures=2))
    for _ in range(2):
        ask(svc)
    third = ask(svc)
    assert len(llm.calls) == 2 and third.status == "unavailable"


def test_a_busy_model_makes_the_next_request_wait_then_refuse():
    import threading
    llm = FakeLlm(model_json([GOOD_CLAIM]), delay=0.6)
    svc = service(TWO_SOURCES, llm, config=settings(llm_max_concurrent=1, llm_queue_timeout_s=0))
    first = []
    worker = threading.Thread(target=lambda: first.append(ask(svc)))
    worker.start()
    import time
    time.sleep(0.2)
    second = ask(svc)
    worker.join()
    assert first[0].status == "answered" and second.status == "unavailable" and len(llm.calls) == 1


# ---- invariants, privacy, tracing, metrics ----

def scenarios():
    yield service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM]))), True
    yield service((), FakeLlm(model_json([GOOD_CLAIM]))), False
    yield service(TWO_SOURCES, FakeLlm(model_json([claim("Invented.", ["S1"], "this text is nowhere in the source")]))), False
    yield service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), visibility=Visibility(hidden={1, 2})), False
    yield service(TWO_SOURCES, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources"))), False
    yield service(TWO_SOURCES, FakeLlm("garbage")), False
    yield service(TWO_SOURCES, FakeLlm(model_json([claim("x", ["S1"], "filed W.P. No. 1234 of 2024")]))), True


def test_no_scenario_returns_answer_text_without_a_valid_citation():
    for svc, should_answer in scenarios():
        result = ask(svc)
        assert isinstance(result, RagAnswer)
        if result.answer is not None:
            assert result.citations and all(c.quotes for c in result.citations) and f"[{result.citations[0].marker}]" in result.answer
        else:
            assert result.citations == [] and result.refusal is not None
        if not should_answer:
            assert result.answer is None


def test_logs_and_traces_hold_no_question_answer_or_document_text(caplog):
    metrics = RagMetrics()
    with caplog.at_level(logging.DEBUG):
        result = ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), metrics=metrics), SECRET_QUESTION)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    for secret in ("confidential settlement", "99,999", "Rajan", "12.03.2023", "W.P. No."):
        assert secret not in logged and secret not in json.dumps(metrics.snapshot())
    assert "rag.stage" in logged and "stage=generate" in logged and result.trace_id in logged


def test_each_stage_is_traced_with_counts_and_the_token_budget_numbers():
    from app.rag.pipeline import StageRunner
    svc = answered()
    result = ask(svc)
    events = {}
    from app.rag.models import RagContext, RagRequest
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    events = {e.stage: e for e in ctx.trace}
    assert list(events) == ["understand", "rewrite", "plan", "retrieve", "fusion", "diversity", "sufficiency", "refine", "rerank", "evidence_diversity", "expansion", "context", "generate", "verify"]
    assert events["context"].counts["sources"] == 2 and events["context"].counts["evidence_tokens"] > 0
    assert events["generate"].counts["prompt_tokens"] == 111 and events["generate"].counts["output_tokens"] == 22
    assert events["verify"].counts["claims_kept"] == 1 and result.status == "answered"


def test_metrics_count_statuses_refusals_tokens_claims_and_latencies_by_code_only():
    metrics = RagMetrics()
    ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), metrics=metrics))
    ask(service((), FakeLlm(model_json()), metrics=metrics))
    ask(service(TWO_SOURCES, FakeLlm(model_json([claim("x", ["S1"], "not in the source anywhere")])), metrics=metrics))
    snap = metrics.snapshot()
    assert snap["requests"] == 3 and snap["by_status"] == {"answered": 1, "insufficient": 2}
    assert snap["by_refusal"] == {"no_evidence": 1, "not_grounded": 1} and snap["tokens"]["prompt"] == 222 and snap["claims"]["kept"] == 1
    assert snap["latency_ms"]["total"]["p95"] >= 0 and "generate" in snap["latency_ms"]["stages"]


def test_the_access_scope_of_the_user_reaches_the_citation_check():
    visibility = Visibility()
    restricted = AccessScope(folders=("clients/raja",))
    ask(service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), visibility=visibility), user=scope(access=restricted))
    assert visibility.calls[0][1] == restricted and {pair[0] for pair in visibility.calls[0][0]} == {1, 2}


def test_an_error_outside_any_stage_still_gives_a_refusal_with_no_text(caplog):
    svc = answered()

    def broken(ctx):
        raise ValueError("boom with Rajan's secret 99,999")
    svc.runner.run = broken
    with caplog.at_level(logging.DEBUG):
        result = ask(svc, SECRET_QUESTION)
    assert result.status == "unavailable" and result.answer is None and result.citations == []
    assert "Rajan" not in result.model_dump_json() and "Rajan" not in "\n".join(r.getMessage() for r in caplog.records)
