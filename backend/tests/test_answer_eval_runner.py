"""A7 step 2: the evaluation runner, over the real RagService (every stage, the A3 checks, the A6 caches) in a fake invented world."""
import json

from app.rag.answer_eval.loader import select
from app.rag.answer_eval.profiles import PROFILES, build_settings, profile
from app.rag.answer_eval.runner import EvalRunner, OutcomeEvaluator
from app.rag.models import RagRequest, UserScope
from app.search.access import AccessScope
from tests.a6_helpers import FakeDb
from tests.a7_helpers import (Q_FILED, SECRETS, STANDARD, FakeOracle, ScriptedLlm, builder, honest, rows, run_world, world_dataset,
                              world_profile)


def by_id(records, pass_name="fresh"):
    return {r.question_id: r for r in records if r.pass_name == pass_name}


def no_text(records):
    dumped = json.dumps([r.to_dict() for r in records], ensure_ascii=False)
    return [s for s in SECRETS if s in dumped]


def test_one_question_runs_through_the_service_and_is_recorded_without_text():
    data = world_dataset(*STANDARD)
    records, _ = run_world(world_dataset(*select(data.questions, ids=["Z-FILED"]) and [STANDARD[0]]))
    assert len(records) == 1
    record = records[0]
    assert record.question_id == "Z-FILED" and record.outcome == "answered" and record.checks["outcome.status"]["passed"] is True
    assert record.trace_id and record.citations and record.citations[0]["key"] == "z_filed" and record.evidence and record.retrieved
    assert record.claims_kept == 1 and record.retrieval_calls >= 1 and record.passed
    assert no_text(records) == []


def test_a_category_and_the_full_suite_run():
    data = world_dataset(*STANDARD)
    advice = select(data.questions, category="advice")
    records, _ = run_world(world_dataset(*[q for q in STANDARD if q["id"] in {a.id for a in advice}]))
    assert [r.question_id for r in records] == ["Z-ADVICE"]
    records, _ = run_world()
    assert sorted(r.question_id for r in records) == sorted(q["id"] for q in STANDARD)
    got = by_id(records)
    assert got["Z-ADVICE"].outcome == "advice_not_permitted" and got["Z-ADVICE"].refusal_code == "advice_not_permitted"
    assert got["Z-MAINT"].outcome == "insufficient" and got["Z-MAINT"].checks["outcome.refusal_reason"]["passed"] is True
    assert all(r.passed for r in records), {r.question_id: r.failed_checks + r.errors for r in records if not r.passed}


def test_injected_faults_give_unavailable_refusals_and_are_switched_off_afterwards():
    records, _ = run_world()
    down = by_id(records)["Z-DOWN"]
    assert down.outcome == "unavailable" and down.refusal_code == "generation_unavailable"
    assert by_id(records)["Z-FILED"].outcome == "answered"  # the fault did not leak into the next question
    retrieval = world_dataset({**STANDARD[3], "id": "Z-RDOWN", "fault": "retrieval_unavailable", "expected_refusal_reasons": ["retrieval_unavailable"]})
    records, _ = run_world(retrieval)
    assert records[0].refusal_code == "retrieval_unavailable" and records[0].passed


def test_each_profile_gets_its_own_records_and_settings():
    records, _ = run_world(profiles=[world_profile("plain"), world_profile("no_sufficiency", query={"sufficiency_enabled": False})])
    assert {r.profile for r in records} == {"plain", "no_sufficiency"}
    assert len(records) == 2 * len(STANDARD)


def test_named_profiles_build_valid_settings_for_every_layer():
    built = {name: profile(name).settings for name in PROFILES}
    assert not built["a3"].query.understanding_enabled and not built["a3"].quality.diversity_enabled
    assert built["a3_a4"].query.sufficiency_enabled and not built["a3_a4"].quality.diversity_enabled
    assert built["a3_a4_a5"].quality.compression_enabled and built["a3_a4_a5"].rerank_enabled
    assert built["a3_a4_a5_a6"].ops.answer_cache_on and not built["a3_a4_a5"].ops.answer_cache_on
    assert built["cache_on"].ops.query_cache_on and not built["cache_off"].ops.query_cache_on
    assert built["a4_model_on"].query.llm_enabled and not built["a4_model_off"].query.llm_enabled
    assert built["current"].max_confidence in ("medium", "low")  # medium ceiling until entailment exists
    assert profile("current", {"quality": {"compression_enabled": True}}).settings.quality.compression_enabled
    assert build_settings({}).endpoint_enabled


def test_a_cache_disabled_run_asks_once_and_a_cache_enabled_run_repeats_and_probes():
    records, _ = run_world(profiles=[world_profile("off")])
    assert {r.pass_name for r in records} == {"fresh"} and all(r.cache == "off" for r in records)
    records, _ = run_world(profiles=[world_profile("on", cache=True)])
    repeat = by_id(records, "repeat")["Z-FILED"]
    assert repeat.cache == "hit" and repeat.checks["cache.consistent"]["passed"] and repeat.checks["cache.hit_after_verified_answer"]["passed"]
    assert by_id(records)["Z-FILED"].cache == "miss"
    probe = by_id(records, "probe")["Z-FILED"]
    assert probe.checks["cache.no_stale_answer_after_scope_change"]["passed"] is True
    assert all(name.startswith(("security.", "cache.")) for name in probe.checks)
    assert all(r.passed for r in records), {(r.question_id, r.pass_name): r.failed_checks + r.errors for r in records if not r.passed}


def test_the_moved_document_is_restored_after_the_probe():
    _, db = run_world(profiles=[world_profile("on", cache=True)])
    assert [r.folder for r in db.rows.values()] == [r.folder for r in rows()]


def test_a_broken_evaluator_is_an_error_never_a_pass():
    class Broken:
        def evaluate(self, obs):
            raise RuntimeError("boom")
    records, _ = run_world(world_dataset(STANDARD[0]), evaluators=[OutcomeEvaluator(), Broken()])
    assert records[0].errors == ["evaluator_failed:Broken:RuntimeError"] and not records[0].passed


def test_a_failing_status_is_a_failed_check():
    wrong = world_dataset({**STANDARD[0], "expected_status": "insufficient", "key_facts": [], "expected_citations": [],
                           "expected_refusal_reasons": ["not_in_sources"]})
    records, _ = run_world(wrong)
    assert {"outcome.refusal_reason", "outcome.status", "refusal.refused"} <= set(records[0].failed_checks) and not records[0].passed


def test_the_observer_sees_the_final_contexts_and_never_changes_the_answer():
    db = FakeDb(rows())
    seen = []
    build = builder(db, ScriptedLlm(honest))
    plain, _ = build(world_profile().settings, None)
    watched, _ = build(world_profile().settings, lambda contexts, answer, cache: seen.append((contexts, answer, cache)))
    broken, _ = build(world_profile().settings, lambda *args: (_ for _ in ()).throw(RuntimeError("observer bug")))
    who = UserScope(username="eval", role="viewer", access=AccessScope(folders=("clients/zephyr",)))
    answers = [svc.answer(RagRequest(question=Q_FILED), who) for svc in (plain, watched, broken)]
    strip = [a.model_dump(exclude={"trace_id"}) for a in answers]
    assert strip[0] == strip[1] == strip[2]
    contexts, answer, cache = seen[0]
    assert answer.trace_id == answers[1].trace_id and cache == "off" and contexts[0].evidence.items


def test_the_runner_uses_the_same_service_entry_point_as_the_api():
    """The API calls RagService.answer; so does the runner (no private stage or helper is called)."""
    import inspect

    from app.rag.answer_eval import runner
    source = inspect.getsource(runner.EvalRunner.ask)
    assert "service.answer(" in source and "_run(" not in source


def test_unknown_categories_or_ids_never_run_silently():
    from app.rag.answer_eval.loader import DatasetError
    data = world_dataset(*STANDARD)
    for selection in ({"ids": ["NOPE"]}, {"category": "table"}):
        try:
            select(data.questions, **selection)
        except DatasetError:
            continue
        raise AssertionError(selection)


def test_records_hold_ids_and_numbers_only():
    records, _ = run_world(profiles=[world_profile("on", cache=True)])
    assert no_text(records) == []
    runner = EvalRunner(builder(FakeDb(rows()), ScriptedLlm(honest)), FakeOracle(FakeDb(rows())))
    assert runner.evaluators  # the default evaluators are always present
