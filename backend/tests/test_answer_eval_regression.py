"""A7 step 8: regression comparison (between runs, between profiles; per question first, so aggregates never hide a decline)."""
import copy

from app.rag.answer_eval.compare import Tolerances, area_of, compare_profiles, compare_records, compare_runs
from tests.a7_helpers import STANDARD, ScriptedLlm, claim_from, honest, reply, run_world, world_dataset, world_profile


def rec(qid, checks, profile="current", language="english", pass_name="fresh", metrics=None, latency=100.0, tokens=200, qhash="h", errors=()):
    passed = all(v is not False for v in checks.values()) and not errors
    return {"profile": profile, "question_id": qid, "pass_name": pass_name, "question_hash": qhash, "language": language, "latency_ms": latency,
            "evidence_tokens": tokens, "prompt_tokens": tokens, "metrics": metrics or {}, "errors": list(errors), "passed": passed,
            "checks": {name: {"passed": value, "detail": ""} for name, value in checks.items()}}


def test_identical_runs_have_no_regression():
    records, _ = run_world()
    dumped = [r.to_dict() for r in records]
    result = compare_records(dumped, copy.deepcopy(dumped))
    assert not result["regressed"] and result["regressions"] == [] and result["security_failures"] == []


def test_a_check_that_starts_failing_is_a_regression_with_its_area():
    base = [rec("Q1", {"citation.quote_in_original_chunk": True, "generation.correct": True})]
    now = [rec("Q1", {"citation.quote_in_original_chunk": False, "generation.correct": True})]
    result = compare_records(base, now)
    assert result["regressed"] and result["regressions"][0]["check"] == "citation.quote_in_original_chunk"
    assert result["by_area"]["citation"] == 1 and result["by_area"]["english"] == 1  # the check, and the English pass rate it lowered


def test_a_regression_is_not_hidden_by_an_improvement_elsewhere():
    base = [rec("Q1", {"generation.correct": True}), rec("Q2", {"generation.correct": False})]
    now = [rec("Q1", {"generation.correct": False}), rec("Q2", {"generation.correct": True})]
    result = compare_records(base, now)
    assert [(i["question_id"], i["check"]) for i in result["regressions"]] == [("Q1", "generation.correct")]


def test_every_area_is_named():
    expected = {"security.unauthorized_citation": "access_control", "security.nonlive_evidence": "live_version", "retrieval.relevant_found": "retrieval",
                "generation.no_blending": "answer_quality", "citation.supports_claim": "citation", "refusal.refused": "refusal",
                "conflict.disclosed": "conflict", "language.detected": "language", "cache.consistent": "cache", "outcome.latency_budget": "latency",
                "security.forbidden_trap_cited": "access_control"}
    assert {name: area_of(name) for name in expected} == expected


def test_security_failures_are_always_listed_even_when_the_baseline_failed_too():
    base = [rec("Q1", {"security.unauthorized_citation": False})]
    result = compare_records(base, copy.deepcopy(base))
    assert result["regressions"] == [] and result["security_failures"][0]["area"] == "access_control" and result["regressed"]


def test_aggregate_metric_language_latency_and_token_declines_are_regressions():
    base = [rec(f"Q{i}", {"x.ok": True}, metrics={"recall": 1.0, "blended_claims": 0}, latency=1000.0, tokens=200) for i in range(4)]
    base += [rec("T1", {"x.ok": True}, language="tamil")]
    now = [rec(f"Q{i}", {"x.ok": True}, metrics={"recall": 0.5, "blended_claims": 1}, latency=4000.0, tokens=400) for i in range(4)]
    now += [rec("T1", {"x.ok": False}, language="tamil")]
    areas = {(i["area"], i["check"]) for i in compare_records(base, now)["regressions"]}
    assert {("retrieval", "recall"), ("answer_quality", "blended_claims"), ("latency", "p95_latency_ms"), ("token_budget", "evidence_tokens"),
            ("tamil", "pass_rate")} <= areas


def test_small_latency_noise_is_not_a_regression():
    base = [rec("Q1", {}, latency=100.0)]
    now = [rec("Q1", {}, latency=180.0)]  # +80%, but only 80 ms
    assert not compare_records(base, now)["regressed"]
    assert compare_records(base, now, Tolerances(latency_min_ms=50))["regressions"][0]["area"] == "latency"


def test_changed_added_and_removed_questions_are_listed_not_compared():
    base = [rec("Q1", {"generation.correct": True}), rec("Q2", {"generation.correct": True})]
    now = [rec("Q1", {"generation.correct": False}, qhash="h2"), rec("Q3", {"generation.correct": True})]
    result = compare_records(base, now)
    assert result["regressions"] == [] and result["changed_questions"] == [["current", "Q1", "fresh"]]
    assert result["added"] == [["current", "Q3", "fresh"]] and result["removed"] == [["current", "Q2", "fresh"]]


def test_cache_regressions_are_detected_on_the_repeat_pass():
    base = [rec("Q1", {"cache.hit_after_verified_answer": True}, pass_name="repeat")]
    now = [rec("Q1", {"cache.hit_after_verified_answer": False}, pass_name="repeat")]
    assert compare_records(base, now)["by_area"] == {"cache": 1}


def test_a_regressed_run_is_detected_end_to_end_against_a_baseline_report():
    good, _ = run_world()

    def broken(question, sources):  # a model change that starts citing the wrong source for one question
        if "file" in question:
            return reply(claims=[claim_from(sources, "for hearing on 03.04.2025", "The Brontide writ petition was filed on 03.04.2025.")])
        return honest(question, sources)
    bad, _ = run_world(llm=ScriptedLlm(broken))
    baseline = {"meta": {"approval": {"by": "reviewer"}, "dataset_hash": "d", "run_id": "r1"}, "records": [r.to_dict() for r in good]}
    current = {"meta": {"dataset_hash": "d", "run_id": "r2"}, "records": [r.to_dict() for r in bad]}
    result = compare_runs(baseline, current)
    assert result["regressed"] and result["baseline_approved"] and result["same_dataset"]
    assert {i["question_id"] for i in result["regressions"] if i["kind"] == "check"} == {"Z-FILED"}
    assert {"answer_quality", "citation"} <= set(result["by_area"])


def test_configuration_comparison_within_one_run():
    records, _ = run_world(profiles=[world_profile("full"), world_profile("starved", min_quote_chars=200)])
    report = {"meta": {}, "records": [r.to_dict() for r in records]}
    result = compare_profiles(report, "full", "starved")
    assert result["regressed"] and "Z-FILED" in {i["question_id"] for i in result["regressions"]}
    assert not compare_profiles(report, "full", "full")["regressed"]
    assert STANDARD and world_dataset
