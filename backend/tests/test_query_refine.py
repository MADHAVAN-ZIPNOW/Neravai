"""A4 step 5: one bounded refinement round, off by default; budgets enforced; scope and caller filters on every search; failure refuses."""
import json

from app.rag.metrics import RagMetrics
from app.rag.models import RagContext, RagRequest, RetrievalResult, SearchRun
from app.rag.query.settings import QuerySettings
from app.rag.service import RagService
from app.search.access import AccessScope
from app.search.result_fusion.service import FusionOutcome
from tests.rag_answer_helpers import FakeLlm, Visibility, WordCounter, candidate, claim, fusion_result, model_json, scope, settings

RAJA = AccessScope(folders=("clients/raja",))
QUESTION = "When was the encroachment notice sent to the respondent?"
GOOD = (candidate(1, "The encroachment notice was sent to the respondent on 12.03.2023."),)
WEAK = (candidate(9, "The marriage was solemnised at the temple."),)
ANSWER = model_json([claim("The notice was sent on 12.03.2023.", ["S1"], "notice was sent to the respondent on 12.03.2023")])


class RoundOrchestrator:
    """Records every plan; returns a hit per query and method; can fail a given round."""

    def __init__(self, fail_round=None):
        self.plans, self.fail_round = [], fail_round

    def run(self, plan, trace_id):
        self.plans.append(plan)
        if self.fail_round == len(self.plans):
            return RetrievalResult(runs=(SearchRun(method="dense", status="error"),), degraded=True, unavailable=True, failed_components=("dense",))
        lists = {q.query_id: {m: ({"chunk_id": 1, "score": 0.5},) for m in plan.methods} for q in plan.queries}
        return RetrievalResult(lists=lists, runs=tuple(SearchRun(method=m, status="ok", hit_count=1) for q in plan.queries for m in plan.methods))


def round_fuse(first, second):
    """Fusion that returns `second` once refinement queries (ids starting with r) are part of the input."""
    seen = []

    def fuse(variations, top_k, filters):
        seen.append(filters)
        refined = any(v.query_id.startswith("r") for v in variations)
        results = [fusion_result(c) for c in (second if refined else first)]
        return FusionOutcome(results=results, total_unique_chunks=len(results), total_input_results=len(results), duplicate_groups=[],
                             suppressed_duplicates=[], trace_id="f")
    fuse.seen = seen
    return fuse


def build(first=WEAK, second=GOOD, refine=True, llm=None, qi_llm=None, fail_round=None, filters=None, **query):
    config = settings(refinement_enabled=refine, query=QuerySettings(**query))
    orchestrator, fuse = RoundOrchestrator(fail_round), round_fuse(first, second)
    svc = RagService(config, counter=WordCounter(), llm=llm or FakeLlm(ANSWER), orchestrator=orchestrator, fuse=fuse, visibility=Visibility(),
                     metrics=RagMetrics(), qi_llm=qi_llm)
    return svc, orchestrator, fuse


def ask(svc, question=QUESTION, filters=None, access=RAJA):
    return svc.answer(RagRequest(question=question, filters=filters or {}), scope(access=access))


def trace(svc, question=QUESTION, access=RAJA):
    return svc.runner.run(RagContext(request=RagRequest(question=question), scope=scope(access=access)))


def test_refinement_is_off_by_default_and_weak_evidence_is_refused_after_one_retrieval():
    from app.rag.settings import RagSettings
    assert RagSettings().refinement_enabled is False
    svc, orchestrator, _ = build(refine=False)
    result = ask(svc)
    assert result.status == "insufficient" and result.answer is None and len(orchestrator.plans) == 1
    assert next(e for e in trace(svc).trace if e.stage == "refine").status == "not_run"  # sufficiency already refused


def test_one_round_can_rescue_weak_evidence_and_then_the_a3_path_answers():
    svc, orchestrator, _ = build()
    result = ask(svc)
    assert result.status == "answered" and len(orchestrator.plans) == 2
    second = orchestrator.plans[1]
    assert all(q.query_id.startswith("r") for q in second.queries) and QUESTION not in [q.text for q in second.queries]
    ctx = trace(build()[0])
    assert ctx.usage.refinement_rounds == 1 and next(e for e in ctx.trace if e.stage == "refine").detail.startswith("rounds=1")


def test_there_is_never_more_than_one_round_and_still_weak_evidence_is_refused():
    llm = FakeLlm(ANSWER)
    svc, orchestrator, _ = build(second=WEAK, llm=llm)
    result = ask(svc)
    assert result.status == "insufficient" and result.answer is None and len(orchestrator.plans) == 2 and llm.calls == []


def test_every_search_of_the_second_round_keeps_the_scope_and_the_callers_filters():
    svc, orchestrator, fuse = build()
    ask(svc, filters={"court": "Madras", "language": "english"})
    for plan in orchestrator.plans:
        for method in plan.methods:
            f = plan.filters_for(method)
            assert f.access == RAJA and f.court == "Madras" and f.language == "english"
    assert all(f.access == RAJA and f.court == "Madras" for f in fuse.seen)  # fusion re-checks with the same scope


def test_the_retrieval_call_budget_stops_the_second_round():
    svc, orchestrator, _ = build(max_retrieval_calls=2)  # the first round already spends 2 (dense + bm25)
    result = ask(svc)
    assert result.status == "insufficient" and len(orchestrator.plans) == 1


def test_the_second_round_is_cut_to_what_the_retrieval_budget_allows():
    svc, orchestrator, _ = build(max_retrieval_calls=4)
    ask(svc)
    assert len(orchestrator.plans) == 2 and len(orchestrator.plans[1].queries) * len(orchestrator.plans[1].methods) <= 2


def test_the_time_budget_stops_the_second_round():
    svc, orchestrator, _ = build(max_query_time_ms=500)  # less than one retrieval deadline (2,000 ms) is left
    assert ask(svc).status == "insufficient" and len(orchestrator.plans) == 1


def test_the_model_token_budget_is_respected_in_the_refinement_round():
    qi = FakeLlm(json.dumps({"status": "ok", "queries": ["encroachment notice date"]}))
    svc, _, _ = build(qi_llm=qi, llm_enabled=True, max_llm_tokens=10)
    ask(svc)
    assert qi.calls == []


def test_model_suggestions_in_the_refinement_round_are_checked_like_any_query():
    qi = FakeLlm(json.dumps({"status": "ok", "queries": ["notice sent 20.03.2023", "encroachment notice dispatch"]}))
    svc, orchestrator, _ = build(qi_llm=qi, llm_enabled=True)
    ask(svc)
    texts = [q.text for q in orchestrator.plans[1].queries]
    assert "encroachment notice dispatch" in texts and not any("20.03.2023" in t for t in texts)  # an invented date never searched


def test_when_the_first_round_found_nothing_relevant_extracted_filters_are_dropped_to_broaden():
    svc, orchestrator, _ = build()
    ask(svc, question="Show me Tamil petitions about the encroachment notice sent to the respondent")
    first, second = orchestrator.plans
    assert first.metadata_filters is not None and second.metadata_filters is None and second.methods == ("dense", "bm25")
    assert second.hard_filters.access == RAJA


def test_a_failing_second_retrieval_ends_in_a_refusal_not_an_answer():
    svc, orchestrator, _ = build(fail_round=2)
    result = ask(svc)
    assert result.status == "insufficient" and result.answer is None and result.retrieval.degraded


def test_the_refinement_trace_has_counts_and_codes_only():
    ctx = trace(build()[0], question="When was the confidential notice sent to Rajan?")
    detail = next(e for e in ctx.trace if e.stage == "refine").detail
    assert "Rajan" not in detail and "confidential" not in detail and "calls=" in detail


def test_a_context_that_already_spent_its_round_is_refused_without_retrieving_again():
    from app.rag.query.models import QueryUsage
    from app.rag.query.refine_stage import RefineStage
    svc, orchestrator, _ = build(refine=True)
    ctx = trace(svc)  # one full run: one refinement round spent
    stage = next(s for s in svc.runner.stages if isinstance(s, RefineStage))
    weak = ctx.but(answer=None, stop_reason=None, sufficiency=ctx.sufficiency.model_copy(update={"decision": "insufficient", "reason": "not_relevant"}),
                   usage=ctx.usage.model_copy(update={"refinement_rounds": 1}))
    calls = len(orchestrator.plans)
    again = stage.run(weak)
    assert len(orchestrator.plans) == calls and again.answer.status == "insufficient" and again.stop_reason
    fresh = weak.but(usage=QueryUsage(started_at=weak.usage.started_at, retrieval_calls=weak.usage.retrieval_calls))
    stage.run(fresh)
    assert len(orchestrator.plans) == calls + 1  # with a round left it does retrieve once
