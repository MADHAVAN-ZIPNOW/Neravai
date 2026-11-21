"""The orchestrator with fake retrievers (no database): success, timeouts, retry, breaker, partial and total failure, fallback, degraded mode."""
import logging
import random
import time

import psycopg
import pytest
from psycopg import errors as pg_errors

from app.rag.models import EvidenceVerdict
from app.rag.pipeline import StageRunner
from app.rag.retrieval import retrievers as retriever_module
from app.rag.retrieval.planner import PlanError, SimplePlanner
from app.rag.retrieval.retrievers import DenseRetriever, SparseRetriever
from app.rag.retrieval.stages import PlanStage, RetrievalStage
from app.search.access import AccessScope
from app.search.filters import SearchFilters
from tests.rag_helpers import (QUESTION, FakeClock, FakeRetriever, RecordingConnections, context, hit, orchestrator, plan, settings)

FOUR = ("dense", "bm25", "metadata_dense", "metadata_bm25")
SCOPE = AccessScope(folders=("clients/raja",))


def fakes(*methods, **kwargs):
    return {m: FakeRetriever(m, hits=[hit(i + 1, score=0.9 - i * 0.1) for i in range(3)], **kwargs) for m in methods}


def four_plan(**kwargs):
    return plan(methods=FOUR, metadata=SearchFilters(court="Madras", access=kwargs.get("access", plan().hard_filters.access)), **kwargs)


def statuses(result):
    return {run.method: run.status for run in result.runs}


# ---- success ----

def test_all_four_searches_run_at_the_same_time_and_every_list_comes_back():
    retrievers = fakes(*FOUR, delay=0.15)
    started = time.monotonic()
    result = orchestrator(retrievers).run(four_plan(), "t1")
    elapsed = time.monotonic() - started
    assert elapsed < 0.45  # four searches of 0.15 s: one after another would take 0.6 s
    assert statuses(result) == {m: "ok" for m in FOUR}
    assert set(result.lists["q0"]) == set(FOUR) and all(len(h) == 3 for h in result.lists["q0"].values())
    assert result.degraded is False and result.unavailable is False and result.failed_components == ()
    assert all(run.attempts == 1 and run.hit_count == 3 and run.breaker_state == "closed" for run in result.runs)


def test_each_search_gets_the_original_question_the_depth_and_its_own_filters():
    retrievers = fakes(*FOUR)
    plan_ = four_plan(top_k=7)
    orchestrator(retrievers).run(plan_, "t1")
    for method, retriever in retrievers.items():
        (call,) = retriever.calls
        assert call["query"] == QUESTION and call["top_k"] == 7
        assert call["filters"] == plan_.filters_for(method)
    assert retrievers["dense"].calls[0]["filters"].court is None and retrievers["metadata_dense"].calls[0]["filters"].court == "Madras"


def test_the_access_scope_reaches_every_search_and_a_plan_without_one_runs_nothing():
    retrievers = fakes(*FOUR)
    orchestrator(retrievers).run(four_plan(access=SCOPE), "t1")
    assert all(call["filters"].access == SCOPE for r in retrievers.values() for call in r.calls)
    retrievers = fakes("dense", "bm25")
    unsafe = plan(methods=("dense", "bm25")).model_copy(update={"hard_filters": SearchFilters(access=None)})
    with pytest.raises(PlanError, match="access scope"):
        orchestrator(retrievers).run(unsafe, "t1")
    assert all(r.calls == [] for r in retrievers.values())


def test_every_search_runs_read_only_with_a_statement_timeout_inside_its_time_limit():
    connections = RecordingConnections()
    orchestrator(fakes("dense", "bm25"), settings(search_timeout_ms=400), connections=connections).run(plan(), "t1")
    assert len(connections.connections) == 2
    for conn in connections.connections:
        assert conn.executed[0][0] == "SET TRANSACTION READ ONLY"
        sql, (value,) = conn.executed[1]
        assert "statement_timeout" in sql and 1 <= int(value) <= 400


def test_the_statement_timeout_never_outlives_the_global_deadline():
    connections = RecordingConnections()
    orchestrator(fakes("dense"), settings(search_timeout_ms=5000, retrieval_deadline_ms=300, total_retrieval_budget_ms=300),
                 connections=connections).run(plan(methods=("dense",)), "t1")
    (value,) = connections.connections[0].executed[1][1]
    assert 1 <= int(value) <= 300  # Postgres stops the query at the deadline, not at the longer per-search limit


# ---- timeouts ----

def test_a_slow_search_is_cut_off_at_its_own_limit_and_the_others_still_answer():
    retrievers = {**fakes("dense", "metadata_dense"), "bm25": FakeRetriever("bm25", delay=2.0)}
    started = time.monotonic()
    result = orchestrator(retrievers, settings(search_timeout_ms=150)).run(plan(methods=("dense", "bm25", "metadata_dense"),
                                                                              metadata=SearchFilters(court="x")), "t1")
    assert time.monotonic() - started < 0.8  # not 2 seconds: the late search is abandoned, not awaited
    assert statuses(result) == {"dense": "ok", "bm25": "timeout", "metadata_dense": "ok"}
    run = next(r for r in result.runs if r.method == "bm25")
    assert run.error_type == "SearchTimeout" and 140 <= run.latency_ms < 400 and "bm25" not in result.lists["q0"]
    assert result.degraded and result.failed_components == ("bm25",) and not result.unavailable


def test_the_global_deadline_ends_everything_even_when_each_search_would_still_be_within_its_own_limit():
    retrievers = fakes("dense", "bm25", delay=2.0)
    started = time.monotonic()
    result = orchestrator(retrievers, settings(search_timeout_ms=5000, retrieval_deadline_ms=200, total_retrieval_budget_ms=200)).run(plan(), "t1")
    assert time.monotonic() - started < 0.7
    assert set(statuses(result).values()) == {"timeout"} and result.unavailable and result.degraded


def test_a_result_that_arrives_after_the_limit_is_discarded():
    retrievers = {"dense": FakeRetriever("dense", hits=[hit(99)], delay=0.5), "bm25": FakeRetriever("bm25", hits=[hit(1)])}
    result = orchestrator(retrievers, settings(search_timeout_ms=150)).run(plan(), "t1")
    time.sleep(0.5)  # the slow search finishes now, in the background
    assert set(result.lists["q0"]) == {"bm25"} and statuses(result)["dense"] == "timeout"


# ---- retry ----

def test_a_transient_error_is_retried_once_after_a_jittered_wait():
    sleeps = []
    flaky = FakeRetriever("bm25", script=[psycopg.OperationalError("connection lost")])
    result = orchestrator({"bm25": flaky}, sleep=sleeps.append, rng=random.Random(4)).run(plan(methods=("bm25",)), "t1")
    assert len(flaky.calls) == 2 and statuses(result) == {"bm25": "ok"} and result.runs[0].attempts == 2
    assert len(sleeps) == 1 and 0 <= sleeps[0] <= 0.05  # the first wait is between 0 and the base (50 ms)
    assert result.degraded is False  # a search that recovered on retry is not a failure


def test_retries_stop_at_the_limit_and_the_waits_grow_exponentially_within_their_ceilings():
    sleeps = []
    always = FakeRetriever("bm25", script=[psycopg.OperationalError("x")] * 4)
    result = orchestrator({"bm25": always}, settings(retry_max=2, search_timeout_ms=5000, retrieval_deadline_ms=5000, total_retrieval_budget_ms=5000),
                          sleep=sleeps.append, rng=random.Random(2)).run(plan(methods=("bm25",)), "t1")
    assert len(always.calls) == 3 and result.runs[0].attempts == 3 and statuses(result) == {"bm25": "error"}
    assert len(sleeps) == 2 and sleeps[0] <= 0.05 and sleeps[1] <= 0.10
    assert result.runs[0].error_type == "OperationalError"


@pytest.mark.parametrize("error, status", [
    (ValueError("bug"), "error"), (pg_errors.SyntaxError("bad sql"), "error"), (pg_errors.QueryCanceled("statement timeout"), "timeout")])
def test_permanent_errors_and_timeouts_are_never_retried(error, status):
    sleeps = []
    broken = FakeRetriever("bm25", script=[error, error])
    result = orchestrator({"bm25": broken}, sleep=sleeps.append).run(plan(methods=("bm25",)), "t1")
    assert len(broken.calls) == 1 and sleeps == [] and statuses(result) == {"bm25": status} and result.runs[0].attempts == 1


def test_no_retry_is_started_when_there_is_no_time_left_for_it():
    slow_then_fail = FakeRetriever("bm25", delay=0.09, script=[psycopg.OperationalError("x")])
    result = orchestrator({"bm25": slow_then_fail}, settings(search_timeout_ms=100, retrieval_deadline_ms=1000), sleep=lambda s: None,
                          rng=random.Random(1)).run(plan(methods=("bm25",)), "t1")
    assert len(slow_then_fail.calls) == 1 and result.runs[0].attempts == 1


def test_retry_can_be_switched_off():
    broken = FakeRetriever("bm25", script=[psycopg.OperationalError("x")])
    result = orchestrator({"bm25": broken}, settings(retry_max=0)).run(plan(methods=("bm25",)), "t1")
    assert len(broken.calls) == 1 and statuses(result) == {"bm25": "error"}


# ---- circuit breaker ----

def test_a_breaker_opens_after_repeated_failures_and_then_skips_the_search_without_calling_it():
    clock = FakeClock()
    broken = FakeRetriever("dense", script=[ValueError("x")] * 5)
    engine = orchestrator({"dense": broken, "bm25": FakeRetriever("bm25")}, settings(breaker_failures=2), breaker_clock=clock)
    for _ in range(2):
        engine.run(plan(), "t1")
    third = engine.run(plan(), "t1")
    assert len(broken.calls) == 2  # not called a third time
    run = next(r for r in third.runs if r.method == "dense")
    assert (run.status, run.attempts, run.breaker_state) == ("circuit_open", 0, "open")
    assert statuses(third)["bm25"] == "ok" and third.degraded and third.failed_components == ("dense",)


def test_breakers_are_per_retriever_one_open_breaker_leaves_the_others_running():
    clock = FakeClock()
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError("x")] * 3), "bm25": FakeRetriever("bm25")}
    engine = orchestrator(retrievers, settings(breaker_failures=1), breaker_clock=clock)
    engine.run(plan(), "t1")
    states = engine.breakers.states()
    assert states["dense"] == "open" and states["bm25"] == "closed"
    engine.run(plan(), "t2")
    assert len(retrievers["bm25"].calls) == 2 and len(retrievers["dense"].calls) == 1


def test_after_the_cool_down_one_probe_goes_through_and_success_closes_the_breaker():
    clock = FakeClock()
    flaky = FakeRetriever("dense", script=[ValueError("x")])  # fails once, then works
    engine = orchestrator({"dense": flaky}, settings(breaker_failures=1, breaker_open_s=20), breaker_clock=clock)
    assert statuses(engine.run(plan(methods=("dense",)), "t1")) == {"dense": "error"}
    assert statuses(engine.run(plan(methods=("dense",)), "t2")) == {"dense": "circuit_open"}
    clock.advance(21)
    probe = engine.run(plan(methods=("dense",)), "t3")
    assert statuses(probe) == {"dense": "ok"} and engine.breakers.get("dense").state == "closed"
    assert statuses(engine.run(plan(methods=("dense",)), "t4")) == {"dense": "ok"}


def test_a_failed_probe_opens_the_breaker_again():
    clock = FakeClock()
    broken = FakeRetriever("dense", script=[ValueError("x")] * 3)
    engine = orchestrator({"dense": broken}, settings(breaker_failures=1, breaker_open_s=20), breaker_clock=clock)
    engine.run(plan(methods=("dense",)), "t1")
    clock.advance(21)
    assert statuses(engine.run(plan(methods=("dense",)), "t2")) == {"dense": "error"}
    assert statuses(engine.run(plan(methods=("dense",)), "t3")) == {"dense": "circuit_open"}


def test_timeouts_count_against_the_breaker_too():
    engine = orchestrator({"dense": FakeRetriever("dense", delay=1.0)}, settings(breaker_failures=1, search_timeout_ms=100), breaker_clock=FakeClock())
    assert statuses(engine.run(plan(methods=("dense",)), "t1")) == {"dense": "timeout"}
    assert statuses(engine.run(plan(methods=("dense",)), "t2")) == {"dense": "circuit_open"}


# ---- partial failure, total failure, degraded mode ----

def test_when_one_search_fails_the_rest_are_used_and_the_result_is_marked_degraded():
    retrievers = {**fakes("bm25", "metadata_bm25"), "dense": FakeRetriever("dense", script=[ValueError("model blew up: " + QUESTION)]),
                  "metadata_dense": FakeRetriever("metadata_dense")}
    result = orchestrator(retrievers).run(four_plan(), "t1")
    assert statuses(result) == {"dense": "error", "bm25": "ok", "metadata_dense": "ok", "metadata_bm25": "ok"}
    assert set(result.lists["q0"]) == {"bm25", "metadata_dense", "metadata_bm25"}
    assert result.degraded and not result.unavailable and result.failed_components == ("dense",)
    assert next(r for r in result.runs if r.method == "dense").error_type == "ValueError"
    assert QUESTION not in repr(result.runs)  # the error message (which could hold the question) is never kept


def test_when_every_search_fails_nothing_is_returned_and_the_result_says_unavailable():
    retrievers = {m: FakeRetriever(m, script=[RuntimeError("x")]) for m in ("dense", "bm25")}
    result = orchestrator(retrievers).run(plan(), "t1")
    assert result.lists == {} and result.unavailable and result.degraded
    assert set(statuses(result).values()) == {"error"} and result.failed_components == ("bm25", "dense")


def test_when_every_breaker_is_open_the_result_is_unavailable_and_nothing_is_called():
    retrievers = {m: FakeRetriever(m) for m in ("dense", "bm25")}
    engine = orchestrator(retrievers, breaker_clock=FakeClock())
    for name in ("dense", "bm25"):
        for _ in range(5):
            engine.breakers.get(name).record_failure("x")
    result = engine.run(plan(), "t1")
    assert result.unavailable and set(statuses(result).values()) == {"circuit_open"}
    assert all(r.calls == [] for r in retrievers.values())


def test_searches_that_all_ran_but_found_nothing_are_not_a_failure():
    result = orchestrator({m: FakeRetriever(m, hits=[]) for m in ("dense", "bm25")}).run(plan(), "t1")
    assert result.unavailable is False and result.degraded is False
    assert result.lists == {"q0": {"dense": (), "bm25": ()}} and all(r.status == "ok" and r.hit_count == 0 for r in result.runs)


def test_a_method_that_is_planned_but_not_registered_is_skipped_not_failed():
    result = orchestrator(fakes("dense", "bm25")).run(plan(methods=("dense", "bm25", "colbert")), "t1")
    skipped = next(r for r in result.runs if r.method == "colbert")
    assert (skipped.status, skipped.error_type, skipped.attempts) == ("skipped", "NotRegistered", 0)
    assert result.degraded is False and not result.unavailable  # ColBERT is off: that is configuration, not a fault


# ---- fallback ----

def test_a_failed_search_is_replaced_by_its_configured_substitute_when_the_plan_lacks_it():
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError("x")]), "bm25": FakeRetriever("bm25", hits=[hit(5)])}
    result = orchestrator(retrievers).run(plan(methods=("dense",)), "t1")
    assert statuses(result) == {"dense": "error", "bm25": "ok"}
    substitute = next(r for r in result.runs if r.method == "bm25")
    assert substitute.fallback_for == "dense" and set(result.lists["q0"]) == {"bm25"}
    assert result.degraded and not result.unavailable and result.failed_components == ("dense",)  # still marked degraded: dense did fail


def test_a_substitute_already_in_the_plan_is_not_run_twice():
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError("x")]), "bm25": FakeRetriever("bm25")}
    orchestrator(retrievers).run(plan(methods=("dense", "bm25")), "t1")
    assert len(retrievers["bm25"].calls) == 1


def test_a_metadata_substitute_is_only_used_when_the_plan_has_metadata_filters():
    config = settings(fallback_map={"dense": ("metadata_bm25",)})
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError("x")]), "metadata_bm25": FakeRetriever("metadata_bm25")}
    result = orchestrator(retrievers, config).run(plan(methods=("dense",)), "t1")
    assert "metadata_bm25" not in statuses(result) and result.unavailable
    with_filters = orchestrator({"dense": FakeRetriever("dense", script=[ValueError("x")]), "metadata_bm25": FakeRetriever("metadata_bm25")}, config)
    result = with_filters.run(plan(methods=("dense",), metadata=SearchFilters(court="x")), "t1")
    assert statuses(result)["metadata_bm25"] == "ok"


def test_a_substitute_keeps_the_access_scope_and_is_not_run_if_its_breaker_is_open():
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError("x")]), "bm25": FakeRetriever("bm25")}
    result = orchestrator(retrievers).run(plan(methods=("dense",), access=SCOPE), "t1")
    assert retrievers["bm25"].calls[0]["filters"].access == SCOPE and statuses(result)["bm25"] == "ok"
    engine = orchestrator({"dense": FakeRetriever("dense", script=[ValueError("x")]), "bm25": FakeRetriever("bm25")}, breaker_clock=FakeClock())
    for _ in range(5):
        engine.breakers.get("bm25").record_failure("x")
    result = engine.run(plan(methods=("dense",)), "t1")
    assert statuses(result) == {"dense": "error", "bm25": "circuit_open"} and result.unavailable


def test_no_substitute_is_started_when_the_deadline_is_already_spent():
    retrievers = {"dense": FakeRetriever("dense", delay=1.0), "bm25": FakeRetriever("bm25")}
    result = orchestrator(retrievers, settings(search_timeout_ms=100, retrieval_deadline_ms=100, total_retrieval_budget_ms=100)).run(
        plan(methods=("dense",)), "t1")
    skipped = next(r for r in result.runs if r.method == "bm25")
    assert (skipped.status, skipped.error_type, skipped.fallback_for) == ("skipped", "DeadlineExhausted", "dense")
    assert retrievers["bm25"].calls == [] and result.unavailable


# ---- the embedding dependency (real DenseRetriever, fake search functions) ----

@pytest.fixture
def fake_searches(monkeypatch):
    calls = {"dense": 0}

    def dense(conn, vector, filters, top_k):
        calls["dense"] += 1
        return [hit(1)]
    monkeypatch.setattr(retriever_module, "dense_search", dense)
    monkeypatch.setattr(retriever_module, "sparse_search", lambda conn, query, filters, top_k, mode="any": [hit(2)])
    return calls


def real(methods=("dense", "bm25", "metadata_dense", "metadata_bm25")):
    return {m: (DenseRetriever(m) if "dense" in m else SparseRetriever(m)) for m in methods}


def test_the_query_is_embedded_once_however_many_dense_searches_need_it(fake_searches):
    embedded = []
    result = orchestrator(real(), embed=lambda text: embedded.append(text) or [0.1]).run(four_plan(), "t1")
    assert embedded == [QUESTION] and fake_searches["dense"] == 2 and not result.degraded


def test_when_the_embedding_fails_dense_searches_fail_but_bm25_carries_on_and_the_embedding_is_named(fake_searches):
    embedded = []

    def broken(text):
        embedded.append(text)
        raise RuntimeError("model crashed: " + text)
    result = orchestrator(real(), embed=broken).run(four_plan(), "t1")
    assert len(embedded) == 1  # tried once, the failure is remembered for the other dense search
    assert statuses(result) == {"dense": "error", "bm25": "ok", "metadata_dense": "error", "metadata_bm25": "ok"}
    assert result.degraded and set(result.failed_components) == {"dense", "metadata_dense", "embedding"}
    assert all(r.dependency == "embedding" for r in result.runs if r.status == "error") and QUESTION not in repr(result.runs)
    assert fake_searches["dense"] == 0 and set(result.lists["q0"]) == {"bm25", "metadata_bm25"}


def test_the_embedding_has_its_own_breaker_and_a_dense_breaker_is_not_charged_for_it(fake_searches):
    clock, attempts = FakeClock(), []

    def broken(text):
        attempts.append(1)
        raise RuntimeError("x")
    engine = orchestrator(real(("dense", "bm25")), settings(breaker_failures=2), embed=broken, breaker_clock=clock)
    for _ in range(2):
        engine.run(plan(), "t")
    assert engine.breakers.get("embedding").state == "open" and engine.breakers.get("dense").state == "closed"
    third = engine.run(plan(), "t")
    assert len(attempts) == 2 and next(r for r in third.runs if r.method == "dense").error_type == "DependencyUnavailable"
    assert statuses(third)["bm25"] == "ok"


def test_the_real_dense_search_is_called_with_the_embedding_the_plans_filters_and_depth(monkeypatch):
    seen = {}
    monkeypatch.setattr(retriever_module, "dense_search", lambda conn, vector, filters, top_k: seen.update(v=vector, f=filters, k=top_k) or [hit(1)])
    orchestrator(real(("dense",)), embed=lambda text: [0.5, 0.5]).run(plan(methods=("dense",), access=SCOPE, top_k=9), "t1")
    assert seen["v"] == [0.5, 0.5] and seen["k"] == 9 and seen["f"].access == SCOPE


# ---- telemetry ----

def test_telemetry_has_codes_and_counts_only_never_the_question_or_an_error_message(caplog):
    retrievers = {"dense": FakeRetriever("dense", script=[ValueError(QUESTION)]), "bm25": FakeRetriever("bm25")}
    from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
    from tests.rag_helpers import NullConnections
    engine = ConcurrentOrchestrator(settings(), retrievers=retrievers, connections=NullConnections(), embed=lambda t: [0.0])  # default logging sink
    with caplog.at_level(logging.INFO, logger="rag.retrieval"):
        result = engine.run(plan(), "trace-77")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "trace=trace-77" in text and "method=dense status=error" in text and "error=ValueError" in text and "method=bm25 status=ok" in text
    assert "degraded=True" in text and "unavailable=False" in text and "hits=" in text
    assert QUESTION not in text and "Rajan" not in text and result.elapsed_ms >= 0


def test_the_telemetry_sink_receives_one_run_per_search_with_the_trace_id():
    received = []
    orchestrator(fakes("dense", "bm25"), sink=lambda trace, run: received.append((trace, run.method, run.status))).run(plan(), "t9")
    assert sorted(received) == [("t9", "bm25", "ok"), ("t9", "dense", "ok")]


# ---- as pipeline stages ----

def pipeline(retrievers, config=None, **kwargs):
    config = config or settings()
    engine = orchestrator(retrievers, config, **kwargs)
    return StageRunner([PlanStage(SimplePlanner(config)), RetrievalStage(engine)], config), engine


def test_the_plan_and_retrieve_stages_fill_the_context_and_trace_the_searches():
    runner, _ = pipeline(fakes("dense", "bm25"))
    result = runner.run(context(access=SCOPE))
    assert result.plan.methods == ("dense", "bm25") and result.retrieval.lists["q0"].keys() == {"dense", "bm25"}
    assert [(e.stage, e.status) for e in result.trace] == [("plan", "ok"), ("retrieve", "ok")]
    assert result.trace[1].counts["searches"] == 2 and result.trace[1].counts["searches_failed"] == 0
    assert result.degraded is False and result.stop_reason is None and len(result.searches) == 2


def test_a_partial_failure_marks_the_context_degraded_with_the_reason_and_the_pipeline_continues():
    runner, _ = pipeline({"dense": FakeRetriever("dense", script=[ValueError("x")]), "bm25": FakeRetriever("bm25")})
    result = runner.run(context())
    assert result.degraded and result.degraded_reasons == ("retrieval:dense:error",) and result.stop_reason is None
    assert result.trace[1].counts["searches_failed"] == 1


def test_total_failure_stops_the_pipeline_with_unavailable_and_an_insufficient_evidence_verdict():
    runner, _ = pipeline({m: FakeRetriever(m, script=[RuntimeError("x")]) for m in ("dense", "bm25")})

    class Later:
        name, required = "sufficiency", False
        calls = 0

        def enabled(self, s):
            return True

        def run(self, ctx):
            Later.calls += 1
            return ctx
    runner.stages.append(Later())
    result = runner.run(context())
    assert result.stop_reason == "unavailable" and result.degraded and "retrieval:unavailable" in result.degraded_reasons
    assert result.verdict == EvidenceVerdict(verdict="insufficient", reasons=("retrieval_unavailable",))
    assert result.candidates == () and Later.calls == 0  # nothing was made up and no later stage ran
    assert [(e.stage, e.status) for e in result.trace][-1] == ("sufficiency", "not_run")


def test_the_pipeline_never_adds_candidates_or_an_answer_when_retrieval_is_unavailable():
    runner, _ = pipeline({m: FakeRetriever(m, script=[RuntimeError("x")]) for m in ("dense", "bm25")})
    result = runner.run(context())
    assert result.candidates == () and result.dropped == () and result.retrieval.lists == {}


def test_a_plan_the_planner_cannot_make_is_a_required_stage_failure():
    from app.rag.pipeline import PipelineError
    runner, _ = pipeline(fakes("dense"), settings(search_plan=("metadata_dense",)))
    with pytest.raises(PipelineError) as raised:
        runner.run(context())
    assert raised.value.stage == "plan" and raised.value.error_type == "PlanError"
