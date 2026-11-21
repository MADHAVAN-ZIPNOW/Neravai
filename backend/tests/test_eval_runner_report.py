"""Runner, report and regression comparison on the synthetic fixture (invented data, no database, no model)."""
import json

import pytest

from app.rag.eval import cli, selftest
from app.rag.eval.compare import compare_reports, render_comparison
from app.rag.eval.labels import Resolution
from app.rag.eval.report import build_report, render_markdown, result_rows
from app.rag.eval.runner import EvalRunner
from app.rag.eval.selftest import SyntheticBackend, questions, relevant_chunk, resolver
from app.rag.eval.settings import DIRECTIONAL_BANNER, EvalSettings


def run(degraded=False, backend=None, resolve=resolver, qs=None, settings=None, label="r"):
    settings = settings or EvalSettings(min_questions_for_gate=100)
    qs = qs or questions()
    results = EvalRunner(None, backend or SyntheticBackend(degraded), settings, resolve).run(qs)
    return results, build_report(results, {"label": label, "dataset_hash": "h1", "embedding_tag": "t"}, settings)


def stat(report, method, metric, scope="overall"):
    return (report["overall"] if scope == "overall" else report["segments"][scope])["methods"][method][metric]["mean"]


def test_every_list_is_scored_against_the_labels():
    _, good = run()
    assert stat(good, "dense", "recall@10") == 1.0 and stat(good, "dense", "mrr") == 1.0 and stat(good, "dense", "ndcg@10") == 1.0
    assert stat(good, "rrf", "precision@5") == pytest.approx(0.2)  # one relevant chunk among five
    assert stat(good, "dense", "page_coverage@10") == 1.0
    assert set(good["overall"]["methods"]) == {"dense", "bm25", "rrf"}


def test_a_relevant_chunk_ranked_fifteenth_counts_only_from_recall_at_20():
    _, bad = run(degraded=True)
    assert stat(bad, "dense", "recall@10") == 0.0 and stat(bad, "dense", "recall@20") == 1.0
    assert stat(bad, "dense", "mrr") == pytest.approx(1 / 15) and stat(bad, "dense", "ndcg@10") == 0.0
    assert stat(bad, "bm25", "recall@10") == 1.0 and stat(bad, "rrf", "recall@10") == 1.0  # fusion rescues it


def test_segments_cover_languages_and_tags_with_their_own_sample_sizes():
    _, report = run()
    sizes = {key: seg["n"] for key, seg in report["segments"].items()}
    assert sizes == {"language:english": 6, "language:tamil": 4, "language:mixed": 2, "tag:case_number": 4}
    assert report["segments"]["language:tamil"]["methods"]["dense"]["recall@10"]["n"] == 4


def test_what_each_method_adds_to_the_fusion_is_measured_by_leaving_it_out():
    _, bad = run(degraded=True)
    contribution = bad["overall"]["contribution"]
    assert contribution["bm25"]["mean_recall10_loss_without"] == pytest.approx(1.0)  # without bm25 the fused top 10 loses the chunk
    assert contribution["dense"]["mean_recall10_loss_without"] == pytest.approx(0.0)
    assert contribution["bm25"]["supplied"] == 12 and contribution["dense"]["supplied"] == 12  # both list it within their top 20
    _, good = run()
    assert good["overall"]["contribution"]["dense"]["unique"] == 0  # both methods find the same chunk


def test_questions_whose_labels_no_longer_resolve_are_excluded_not_scored_as_misses():
    def partly_stale(conn, question):
        if question.question_id == "S-01":
            return Resolution(stale=[{"label": "1", "reason": "document is not active"}], required_pages={("doc-1", 1)})
        if question.question_id == "S-02":
            return Resolution(relevance={relevant_chunk(2): 2}, stale=[{"label": "2", "reason": "evidence quote not found on these pages"}])
        return resolver(conn, question)
    _, report = run(resolve=partly_stale)
    assert report["run"]["n_questions"] == 11 and report["run"]["n_excluded"] == 1
    assert report["excluded"] == [{"question_id": "S-01", "reason": "all labels are stale"}]
    assert report["stale_labels"] == {"S-02": [{"label": "2", "reason": "evidence quote not found on these pages"}]}
    assert "S-01" in render_markdown(report) and "stale" in render_markdown(report).lower()


def test_a_failing_method_is_recorded_and_the_run_carries_on():
    class Flaky(SyntheticBackend):
        def search(self, question, method, top_k):
            if method == "bm25":
                raise RuntimeError("secret detail: " + question.question)
            return super().search(question, method, top_k)
    results, report = run(backend=Flaky())
    assert all(r.methods["bm25"].error == "RuntimeError" for r in results)  # only the type is kept, never the message
    assert report["overall"]["methods"].get("bm25") is None
    assert stat(report, "dense", "recall@10") == 1.0 and stat(report, "rrf", "recall@10") == 1.0
    assert "secret detail" not in json.dumps(report) and "synthetic question" not in json.dumps(report)


def test_unapproved_questions_are_never_run():
    drafts = [q.model_copy(update={"review_status": "draft", "reviewer": None, "reviewed_at": None}) for q in questions()]
    results, report = run(qs=drafts)
    assert results == [] and report["run"]["n_questions"] == 0


def test_every_report_below_the_gate_size_is_labelled_directional():
    _, small = run()
    assert small["run"]["directional"] and small["run"]["banner"] == DIRECTIONAL_BANNER
    assert DIRECTIONAL_BANNER in render_markdown(small)
    _, big = run(settings=EvalSettings(min_questions_for_gate=10))
    assert not big["run"]["directional"] and big["run"]["banner"] is None
    assert "Directional" not in render_markdown(big)


def test_reports_hold_ids_and_numbers_only():
    results, report = run()
    blob = json.dumps(report) + render_markdown(report) + json.dumps(result_rows(results), default=str)
    assert "synthetic question" not in blob and "synthetic chunk" not in blob
    assert "S-01" in json.dumps(report["per_question"]) and "doc-1" not in render_markdown(report)
    rows = result_rows(results)
    assert {r["method"] for r in rows} == {"dense", "bm25", "rrf"} and len(rows) == 36 and rows[0]["ranked_chunk_ids"]


def test_the_markdown_has_a_section_per_language_and_category():
    _, report = run()
    text = render_markdown(report)
    for title in ("## Overall", "## English (6 questions)", "## Tamil (4 questions)", "## Mixed Tamil-English (2 questions)",
                  "## Case-number lookup (4 questions)", "What each method adds to the fusion"):
        assert title in text


# ---- comparison ----

def test_a_planted_regression_is_flagged_overall_and_in_its_segments():
    _, good = run(label="good")
    _, bad = run(degraded=True, label="bad")
    good["run"]["id"], bad["run"]["id"] = 1, 2
    found = compare_reports(bad, good, EvalSettings())
    flagged = {(f["segment"], f["method"], f["metric"]) for f in found["regressions"]}
    assert ("overall", "dense", "recall@10") in flagged and ("language:tamil", "dense", "recall@10") in flagged
    assert ("overall", "dense", "mrr") in flagged and ("overall", "bm25", "recall@10") not in flagged
    assert all(f["n"] and f["delta"] < 0 for f in found["regressions"] if f["metric"] == "recall@10")
    assert found["exit_code"] == 0 and not found["gate_active"] and any("warnings" in n for n in found["notes"])


def test_the_same_run_compared_with_itself_has_no_findings_and_the_reverse_is_an_improvement():
    _, good = run()
    _, bad = run(degraded=True)
    good["run"]["id"], bad["run"]["id"] = 1, 2
    same = compare_reports(good, good, EvalSettings())
    assert same["regressions"] == [] and same["improvements"] == []
    reverse = compare_reports(good, bad, EvalSettings())
    assert reverse["regressions"] == [] and ("dense", "recall@10") in {(f["method"], f["metric"]) for f in reverse["improvements"]}


def test_the_comparison_fails_a_build_only_when_the_gate_is_active():
    gate = EvalSettings(min_questions_for_gate=10)
    _, good = run(settings=gate)
    _, bad = run(degraded=True, settings=gate)
    good["run"]["id"], bad["run"]["id"] = 1, 2
    result = compare_reports(bad, good, gate)
    assert result["gate_active"] and result["exit_code"] == 1
    assert compare_reports(good, good, gate)["exit_code"] == 0


def test_small_changes_below_the_threshold_are_not_flagged_and_latency_rises_are():
    _, good = run()
    _, same = run()
    good["run"]["id"], same["run"]["id"] = 1, 2
    same["per_question"]["S-01"]["methods"]["dense"]["recall@10"] = 0.0  # one question out of twelve: a drop of 0.083
    assert any(f["metric"] == "recall@10" for f in compare_reports(same, good, EvalSettings())["regressions"])
    tolerant = EvalSettings(regression_drop=0.2)
    assert not any(f["metric"] == "recall@10" for f in compare_reports(same, good, tolerant)["regressions"])
    good["overall"]["methods"]["dense"]["latency_ms"]["p95"] = 100.0
    same["overall"]["methods"]["dense"]["latency_ms"]["p95"] = 160.0
    latency = [f for f in compare_reports(same, good, tolerant)["regressions"] if f["metric"] == "latency_p95_ms"]
    assert latency and latency[0]["previous"] == 100.0 and latency[0]["current"] == 160.0
    good["overall"]["methods"]["dense"]["latency_ms"]["p95"] = 0.2  # +50% but only 0.1 ms: timing noise, not a regression
    same["overall"]["methods"]["dense"]["latency_ms"]["p95"] = 0.3
    assert not [f for f in compare_reports(same, good, tolerant)["regressions"] if f["metric"] == "latency_p95_ms"]


def test_runs_on_different_question_sets_are_compared_on_the_shared_questions():
    _, first = run()
    _, second = run(qs=questions()[:6])
    first["run"]["id"], second["run"]["id"] = 1, 2
    second["run"]["dataset_hash"] = "other"
    result = compare_reports(second, first, EvalSettings())
    assert any("question sets differ" in n for n in result["notes"])
    assert "Regressions (0)" in render_comparison(result) and "exit code 0" in render_comparison(result)


# ---- the harness self-test and the command line ----

def test_the_self_test_passes_and_the_ci_command_succeeds(capsys):
    ok, messages = selftest.run_selftest()
    assert ok and "harness OK" in messages[0]
    assert cli.main(["ci"]) == 0
    assert "harness OK" in capsys.readouterr().out


def test_the_command_line_knows_every_command():
    parser = cli.parser()
    for argv in (["run", "--label", "x"], ["report"], ["compare"], ["draft", "--english", "3"], ["export-review", "--out", "f.xlsx"],
                 ["import-review", "f.xlsx", "--partial"], ["list"], ["ci"]):
        assert parser.parse_args(argv).command == argv[0]
    with pytest.raises(SystemExit):
        parser.parse_args(["frobnicate"])
