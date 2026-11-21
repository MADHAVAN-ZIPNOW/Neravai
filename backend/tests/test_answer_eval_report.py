"""A7 step 9: JSON and Markdown reports, the leak guard, baseline approval, regression in a report, and the CLI."""
import json

import pytest

from app.rag.answer_eval import cli, report
from app.rag.answer_eval.records import QuestionRecord
from tests.a7_helpers import SECRETS, ScriptedLlm, claim_from, honest, reply, run_world, world_profile
from tests.a6_helpers import FakeDb
from tests.a7_helpers import FakeOracle, builder, rows, world_dataset, STANDARD
from app.rag.answer_eval.runner import EvalRunner

META = {"dataset_id": "fake-world", "dataset_version": "1.0.0", "dataset_hash": "abc", "origin": "seed", "level": "test", "profiles": {"p": "x"},
        "model": "scripted", "embedder": "none", "token_counter": "words"}


def run_with_runner(profiles=None, llm=None):
    db = FakeDb(rows())
    runner = EvalRunner(builder(db, llm or ScriptedLlm(honest)), FakeOracle(db))
    records = runner.run(world_dataset(*STANDARD).questions, profiles or [world_profile("plain"), world_profile("cached", cache=True)])
    return records, runner.sensitive


def test_json_and_markdown_reports_have_every_section_and_no_text(tmp_path):
    records, sensitive = run_with_runner()
    built = report.build(records, META)
    for section in ("summary", "by_profile", "by_language", "by_category", "language_scorecard", "security", "cache", "latency", "tokens",
                    "failures", "records"):
        assert section in built, section
    assert set(built["by_profile"]) == {"plain", "cached"} and built["cache"]["probes"] == 1 and built["cache"]["hit_rate"] is not None
    assert built["security"]["total_failures"] == 0 and built["meta"]["run_id"]
    paths = report.write(built, tmp_path / "run", sensitive)
    text = "\n".join(p.read_text(encoding="utf-8") for p in paths)
    assert [s for s in SECRETS if s in text] == [] and report.leaks([text], sensitive) == 0
    assert "## Tamil and mixed-language scorecard" in text and "## Per category" in text and "## Security" in text
    assert json.loads(paths[0].read_text(encoding="utf-8"))["records"][0]["question_id"]


def test_the_sensitive_set_holds_question_chunk_answer_and_quote_text():
    _, sensitive = run_with_runner([world_profile()])
    assert "When did Zephyrine Quillfeather file the Brontide writ petition?" in sensitive  # question
    assert "W.P. No. 4321 of 2025 on 14.02.2025" in sensitive  # the quote
    assert any("Marrowvale registry listed the Brontide matter" in s for s in sensitive)  # chunk text the run retrieved
    assert "14.02.2025" in sensitive  # a key fact of the dataset


@pytest.mark.parametrize("leak", ["question", "chunk", "answer", "quote"])
def test_a_report_holding_any_sensitive_text_is_refused_and_nothing_is_written(tmp_path, leak):
    records, sensitive = run_with_runner([world_profile()])
    planted = {"question": "When did Zephyrine Quillfeather file the Brontide writ petition?",
               "chunk": "The Marrowvale registry listed the Brontide matter for hearing on 03.04.2025 before the Glimmerstone bench.",
               "answer": "W.P. No. 4321 of 2025 on 14.02.2025", "quote": "W.P. No. 4321 of 2025 on 14.02.2025"}[leak]
    records[0].checks["outcome.status"]["detail"] = planted  # a bug that copies text into a record
    with pytest.raises(report.ReportLeak) as raised:
        report.write(report.build(records, META), tmp_path / "leaky", sensitive)
    assert "Zephyrine" not in str(raised.value) and not list(tmp_path.iterdir())


def test_approval_and_a_regression_section():
    good, _ = run_with_runner([world_profile()])
    baseline = report.approve(report.build(good, META), "Adv. Reviewer")
    assert baseline["meta"]["approval"]["by"] == "Adv. Reviewer"
    with pytest.raises(ValueError):
        report.approve(baseline, "  ")

    def wrong(question, sources):
        if "file" in question:
            return reply(claims=[claim_from(sources, "for hearing on 03.04.2025", "The Brontide writ petition was filed on 03.04.2025.")])
        return honest(question, sources)
    bad, _ = run_with_runner([world_profile()], ScriptedLlm(wrong))
    current = report.build(bad, META, baseline)
    assert current["regression"]["regressed"] and current["regression"]["baseline_approved"]
    assert "## Regressions against the baseline" in report.markdown(current)


def test_cli_validate_prints_counts_and_no_question_text(capsys):
    assert cli.main(["validate"]) == 0
    out = capsys.readouterr().out
    assert "origin=seed" in out and "language:" in out and "encroachment" not in out and "notice" not in out


def test_cli_refuses_to_run_a_lawyer_dataset(tmp_path, capsys):
    body = {"schema_version": "a7.golden.1", "dataset_id": "lawyer-set", "dataset_version": "1.0.0", "origin": "lawyer", "questions": [{
        "id": "L-001", "question": "A lawyer-approved question text", "language": "english", "categories": ["english"], "expected_status": "answered",
        "key_facts": ["x1"], "sources": [{"ref": "E1", "document": "case-key", "pages": [1, 1]}], "scope": {"folders": ["clients/a"]},
        "origin": "lawyer", "review": {"status": "approved", "reviewer": "Adv. R", "reviewed_at": "2026-11-20T09:00:00"}}]}
    path = tmp_path / "lawyer.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    assert cli.main(["validate", "--lawyer", str(path)]) == 0
    assert cli.main(["run", "--admin-url", "postgresql://x@nowhere:5432/postgres", "--lawyer", str(path)]) == 2
    assert "not run" in capsys.readouterr().out


def test_cli_compare_exits_1_on_a_regression(tmp_path, capsys):
    good, _ = run_with_runner([world_profile()])
    bad = [QuestionRecord(**{k: v for k, v in r.to_dict().items() if k not in ("passed", "failed_checks")}) for r in good]
    bad[0].checks["generation.correct"] = {"passed": False, "detail": "0/1"}
    (tmp_path / "base.json").write_text(json.dumps(report.build(good, META)), encoding="utf-8")
    (tmp_path / "now.json").write_text(json.dumps(report.build(bad, META)), encoding="utf-8")
    assert cli.main(["compare", str(tmp_path / "base.json"), str(tmp_path / "base.json")]) == 0
    assert cli.main(["compare", str(tmp_path / "base.json"), str(tmp_path / "now.json"), "--out", str(tmp_path / "reg")]) == 1
    assert (tmp_path / "reg.md").exists() and "regressed=True" in capsys.readouterr().out
    assert cli.main(["run", "--admin-url", "x", "--profiles", "nope"]) == 2


def test_cli_compare_profiles_and_approve(tmp_path):
    records, _ = run_with_runner([world_profile("full"), world_profile("starved", min_quote_chars=200)])
    path = tmp_path / "r.json"
    path.write_text(json.dumps(report.build(records, META)), encoding="utf-8")
    assert cli.main(["compare-profiles", str(path), "full", "starved"]) == 1
    assert cli.main(["approve", str(path), "--by", "Adv. Reviewer"]) == 0
    assert json.loads(path.read_text(encoding="utf-8"))["meta"]["approval"]["by"] == "Adv. Reviewer"
    assert run_world and world_profile
