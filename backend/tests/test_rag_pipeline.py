"""The stage runner: order, feature flags, failure policy, early stop, and traces that never hold text."""
import json
import logging

import pytest

from app.rag.models import RagContext, RagRequest, TraceEvent, UserScope
from app.rag.pipeline import LoggingSink, PipelineError, StageRunner
from app.rag.settings import RagSettings

SECRET = "confidential question about the Rajan dispute"
SETTINGS = RagSettings()


class FakeStage:
    def __init__(self, name, run=None, required=False, enabled=True):
        self.name, self.required, self._enabled, self._run, self.calls = name, required, enabled, run, 0

    def enabled(self, settings):
        return self._enabled

    def run(self, ctx):
        self.calls += 1
        return self._run(ctx) if self._run else ctx


class Clock:
    """Each reading moves 10 ms on, so every stage takes exactly 10 ms."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 0.010
        return self.now


class Capture:
    def __init__(self):
        self.events = []

    def emit(self, ctx, event):
        self.events.append((ctx.trace_id, event))


def context():
    return RagContext(request=RagRequest(question=SECRET), scope=UserScope(username="asha", role="viewer"))


def runner(*stages, sink=None, clock=None):
    return StageRunner(list(stages), SETTINGS, clock=clock or Clock(), sink=sink or Capture())


def test_stages_run_in_order_and_each_is_traced_with_its_timing():
    order = []
    stages = [FakeStage(n, lambda ctx, n=n: order.append(n) or ctx) for n in ("plan", "retrieve", "fuse")]
    result = runner(*stages).run(context())
    assert order == ["plan", "retrieve", "fuse"]
    assert [(e.stage, e.status) for e in result.trace] == [("plan", "ok"), ("retrieve", "ok"), ("fuse", "ok")]
    assert all(e.latency_ms == pytest.approx(10.0) for e in result.trace)
    assert result.trace[0].counts == {"candidates": 0, "dropped": 0, "searches": 0, "searches_failed": 0}


def test_a_stage_that_is_switched_off_is_skipped_and_never_run():
    off = FakeStage("rerank", enabled=False)
    result = runner(FakeStage("fuse"), off, FakeStage("authority")).run(context())
    assert off.calls == 0
    assert [(e.stage, e.status, e.detail) for e in result.trace] == [("fuse", "ok", None), ("rerank", "skipped", "disabled"), ("authority", "ok", None)]
    assert result.degraded is False  # being off is the normal safe state, not a degradation


def test_an_optional_stage_that_fails_degrades_the_answer_and_the_pipeline_carries_on():
    def boom(ctx):
        raise ValueError(SECRET)
    after = FakeStage("sufficiency")
    result = runner(FakeStage("fuse", required=True), FakeStage("authority", boom), after).run(context())
    assert after.calls == 1
    assert result.degraded and result.degraded_reasons == ("authority:ValueError",)
    assert [(e.stage, e.status, e.detail) for e in result.trace][1] == ("authority", "degraded", "ValueError")


def test_a_required_stage_that_fails_stops_everything_and_keeps_what_was_gathered():
    def boom(ctx):
        raise RuntimeError(SECRET)
    later = FakeStage("fuse")
    with pytest.raises(PipelineError) as raised:
        runner(FakeStage("plan"), FakeStage("retrieve", boom, required=True), later).run(context())
    error = raised.value
    assert (error.stage, error.error_type) == ("retrieve", "RuntimeError") and later.calls == 0
    assert [(e.stage, e.status) for e in error.context.trace] == [("plan", "ok"), ("retrieve", "failed")]
    assert SECRET not in str(error)  # the exception text (which could hold user text) is not repeated


def test_a_stage_can_end_the_pipeline_cleanly_and_the_rest_is_traced_as_not_run():
    later = [FakeStage("sufficiency"), FakeStage("refine")]
    result = runner(FakeStage("retrieve", lambda ctx: ctx.but(stop_reason="unavailable")), *later).run(context())
    assert all(s.calls == 0 for s in later)
    assert [(e.stage, e.status, e.detail) for e in result.trace] == [
        ("retrieve", "ok", None), ("sufficiency", "not_run", "unavailable"), ("refine", "not_run", "unavailable")]


def test_the_runner_never_changes_the_context_it_was_given():
    original = context()
    runner(FakeStage("a"), FakeStage("b")).run(original)
    assert original.trace == () and original.degraded is False


def test_stage_names_must_be_unique():
    with pytest.raises(ValueError, match="unique"):
        StageRunner([FakeStage("fuse"), FakeStage("fuse")], SETTINGS)


def test_a_stage_gets_exactly_the_context_the_previous_one_returned():
    seen = []
    result = runner(FakeStage("one", lambda ctx: ctx.degrade("x")), FakeStage("two", lambda ctx: seen.append(ctx.degraded_reasons) or ctx)).run(context())
    assert seen == [("x",)] and result.degraded_reasons == ("x",)


def test_traces_and_events_hold_no_question_text():
    sink = Capture()

    def boom(ctx):
        raise ValueError(SECRET)
    result = runner(FakeStage("plan"), FakeStage("optional", boom), sink=sink).run(context())
    dumped = json.dumps([e.model_dump(mode="json") for e in result.trace]) + json.dumps([e.model_dump(mode="json") for _id, e in sink.events])
    assert SECRET not in dumped and "Rajan" not in dumped
    assert {trace_id for trace_id, _ in sink.events} == {result.trace_id}
    assert [e.stage for _id, e in sink.events] == ["plan", "optional"]


def test_the_default_sink_writes_a_structured_line_without_text(caplog):
    ctx = context()
    with caplog.at_level(logging.INFO, logger="rag.pipeline"):
        LoggingSink().emit(ctx, TraceEvent(stage="fuse", status="ok", latency_ms=12.3, counts={"candidates": 4}))
    line = caplog.records[0].getMessage()
    assert ctx.trace_id in line and "stage=fuse" in line and "status=ok" in line and "candidates" in line
    assert SECRET not in line


def test_the_default_runner_logs_without_a_sink_argument(caplog):
    with caplog.at_level(logging.INFO, logger="rag.pipeline"):
        StageRunner([FakeStage("fuse")], SETTINGS).run(context())
    assert any("stage=fuse" in r.getMessage() for r in caplog.records)
