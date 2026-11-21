"""Evaluation reports: JSON (machine-readable) and Markdown (human-readable).

Contents: run metadata, summary, per profile / language / category, the Tamil and mixed scorecard, security, latency, token and cache
figures, the failure list, an optional regression list, and every per-question record. Only ids, codes, numbers, pass/fail, configuration
identifiers and trace ids. Before anything is written, both texts are scanned for every sensitive string the run saw (question, chunk,
answer, quote, rewrite and entity text, and the dataset's facts): a match refuses the write (ReportLeak) and nothing reaches the disk.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from typing import Dict, Iterable, List, Optional, Sequence

from app.rag.answer_eval import aggregate
from app.rag.answer_eval.compare import compare_runs
from app.rag.answer_eval.language_eval import SEED_LABEL, scorecard
from app.rag.answer_eval.records import QuestionRecord

LEVELS = ("unit and integration tests: pass/fail checks of every evaluator rule (pytest)",
          "seed-corpus smoke evaluation: invented documents and questions with author labels (what an 'origin: seed' report is)",
          "lawyer-approved golden-question evaluation: needs approved questions; until then no quality claim may rest on these numbers")
MIN_SENSITIVE = 6


class ReportLeak(RuntimeError):
    """A report would contain text from a question, chunk, answer, quote or the dataset. The message names no text."""


def config_id(settings) -> str:
    return hashlib.sha256(settings.model_dump_json().encode("utf-8")).hexdigest()[:12]


def _latency(records: Sequence[QuestionRecord]) -> dict:
    values = sorted(r.latency_ms for r in records)
    if not values:
        return {}
    return {"p50_ms": round(median(values), 1), "p95_ms": round(values[min(len(values) - 1, int(round(0.95 * (len(values) - 1))))], 1),
            "max_ms": round(values[-1], 1), "mean_ms": round(mean(values), 1)}


def _tokens(records: Sequence[QuestionRecord]) -> dict:
    if not records:
        return {}
    return {name: round(mean(getattr(r, name) for r in records), 1) for name in ("prompt_tokens", "output_tokens", "evidence_tokens")} | {
        "retrieval_calls_mean": round(mean(r.retrieval_calls for r in records), 2)}


def _security(records: Sequence[QuestionRecord]) -> dict:
    names = sorted({n for r in records for n in r.checks if n.startswith("security.") or n.startswith("cache.no_stale")})
    return {"failures": {n: sum(1 for r in records if r.checks.get(n, {}).get("passed") is False) for n in names},
            "total_failures": sum(1 for r in records for n in names if r.checks.get(n, {}).get("passed") is False)}


def _cache(records: Sequence[QuestionRecord]) -> dict:
    repeat = [r for r in records if r.pass_name == "repeat"]
    probe = [r for r in records if r.pass_name == "probe"]
    if not repeat and not probe:
        return {"enabled_profiles": []}
    return {"enabled_profiles": sorted({r.profile for r in repeat}), "repeat_runs": len(repeat),
            "hit_rate": round(sum(1 for r in repeat if r.cache == "hit") / len(repeat), 3) if repeat else None,
            "consistent": aggregate.check_rate(repeat, "cache.consistent"), "hit_after_verified": aggregate.check_rate(repeat, "cache.hit_after_verified_answer"),
            "probes": len(probe), "probe_no_stale": aggregate.check_rate(probe, "cache.no_stale_answer_after_scope_change")}


def build(records: Sequence[QuestionRecord], meta: dict, baseline: Optional[dict] = None) -> dict:
    fresh = aggregate.fresh(records)
    profiles = sorted({r.profile for r in records})
    report = {
        "meta": {**meta, "levels": LEVELS, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "summary": aggregate.summary(fresh),
        "by_profile": aggregate.by_profile(fresh), "by_language": aggregate.by_language(fresh), "by_category": aggregate.by_category(fresh),
        "language_scorecard": scorecard(records, meta.get("origin", "seed"), meta.get("approved_languages", ())),
        "security": _security(records), "cache": _cache(records),
        "latency": {p: _latency([r for r in fresh if r.profile == p]) for p in profiles},
        "tokens": {p: _tokens([r for r in fresh if r.profile == p]) for p in profiles},
        "failures": [{"question_id": r.question_id, "profile": r.profile, "pass": r.pass_name, "language": r.language, "categories": r.categories,
                      "failed_checks": r.failed_checks, "errors": r.errors, "trace_id": r.trace_id} for r in records if not r.passed],
        "records": [r.to_dict() for r in records],
    }
    report["meta"]["run_id"] = hashlib.sha256(json.dumps(report["records"], sort_keys=True).encode()).hexdigest()[:12]
    if baseline is not None:
        report["regression"] = compare_runs(baseline, report)
    return report


def approve(report: dict, approver: str) -> dict:
    """Mark a report as the approved baseline later runs are compared with."""
    if not approver.strip():
        raise ValueError("an approval needs the approver's name")
    approved = json.loads(json.dumps(report))
    approved["meta"]["approval"] = {"by": approver.strip(), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return approved


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> List[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join("-" if v is None else str(v) for v in row) + " |" for row in rows]
    return out + [""]


def markdown(report: dict) -> str:
    meta, s = report["meta"], report["summary"]
    out = [f"# RAG answer evaluation (A7): {meta.get('dataset_id')} {meta.get('dataset_version')}", "",
           f"**Level: {meta.get('level', SEED_LABEL)}.**", "",
           f"Run `{meta.get('run_id')}`; dataset hash `{meta.get('dataset_hash')}`; model {meta.get('model')}; embedder {meta.get('embedder')}; "
           f"token counter {meta.get('token_counter')}; profiles: {', '.join(meta.get('profiles', {}))}.", "",
           "Evaluation levels:", ""] + [f"- {lvl}" for lvl in meta["levels"]] + ["", "## Summary (fresh runs)", ""]
    out += _table(("runs", "passed", "failed", "pass rate", "errors", "security failures"),
                  [(s["runs"], s["passed"], s["failed"], s["pass_rate"], s["errors"], report["security"]["total_failures"])])
    key = ("pass_rate", "recall", "precision", "context_precision", "context_recall", "completeness", "faithfulness")
    out += ["## Per profile", ""] + _table(("profile",) + key, [(p, g["pass_rate"], *(g["metrics"].get(k) for k in key[1:]))
                                                               for p, g in report["by_profile"].items()])
    card = report["language_scorecard"]
    cols = ("retrieval_recall", "retrieval_precision", "answer_correctness", "citation_validity", "exact_quote_validity", "grounding_faithfulness",
            "blending_free", "refusal_correctness", "detection_accuracy", "cross_language_found")
    out += ["## Tamil and mixed-language scorecard", "", f"_{SEED_LABEL}_ (unless a row says 'lawyer-approved questions')", ""]
    out += _table(("language", "runs") + cols, [(lang, row["runs"], *(row[c] for c in cols)) for lang, row in card.items()])
    out += ["## Per category", ""] + _table(("category", "runs", "pass rate", "failed"),
                                            [(c, g["runs"], g["pass_rate"], g["failed"]) for c, g in report["by_category"].items()])
    out += ["## Check pass rates", ""] + _table(("check", "pass rate", "failures"),
                                                [(n, r, s["check_failures"][n]) for n, r in s["checks"].items()])
    out += ["## Security", ""] + _table(("check", "failures"), report["security"]["failures"].items())
    out += ["## Cache", "", "```", json.dumps(report["cache"], indent=1), "```", ""]
    out += ["## Latency and tokens", ""] + _table(("profile", "p50 ms", "p95 ms", "max ms", "prompt tokens", "output tokens", "evidence tokens"),
                                                  [(p, l.get("p50_ms"), l.get("p95_ms"), l.get("max_ms"), report["tokens"][p].get("prompt_tokens"),
                                                    report["tokens"][p].get("output_tokens"), report["tokens"][p].get("evidence_tokens"))
                                                   for p, l in report["latency"].items()])
    out += ["## Failures", ""] + _table(("question", "profile", "pass", "language", "failed checks", "errors", "trace"),
                                        [(f["question_id"], f["profile"], f["pass"], f["language"], ", ".join(f["failed_checks"]), ", ".join(f["errors"]),
                                          f["trace_id"]) for f in report["failures"]])
    if "regression" in report:
        reg = report["regression"]
        out += ["## Regressions against the baseline", "", f"Baseline approved: {reg['baseline_approved']}; same dataset: {reg['same_dataset']}.", ""]
        out += _table(("kind", "area", "profile", "question", "pass", "check", "detail"),
                      [(i["kind"], i["area"], i["profile"], i["question_id"], i["pass"], i["check"], i["detail"])
                       for i in reg["regressions"] + reg["security_failures"]])
    return "\n".join(out) + "\n"


def regression_markdown(result: dict) -> str:
    out = ["# RAG evaluation regression report", "", f"Regressed: **{result['regressed']}**. Baseline approved: {result.get('baseline_approved')}. "
           f"Same dataset: {result.get('same_dataset')}.", "", "By area: " + json.dumps(result["by_area"]), ""]
    out += _table(("kind", "area", "profile", "question", "pass", "language", "check", "detail"),
                  [(i["kind"], i["area"], i["profile"], i["question_id"], i["pass"], i["language"], i["check"], i["detail"])
                   for i in result["regressions"] + result["security_failures"]])
    out += [f"Changed questions (not compared): {len(result['changed_questions'])}; added: {len(result['added'])}; removed: {len(result['removed'])}."]
    return "\n".join(out) + "\n"


def leaks(texts: Sequence[str], sensitive: Iterable[str]) -> int:
    """How many sensitive strings appear in the texts (the strings themselves are never returned)."""
    body = "\n".join(texts)
    return sum(1 for s in set(sensitive) if len(s.strip()) >= MIN_SENSITIVE and s.strip() in body)


def write(report: dict, stem: Path, sensitive: Iterable[str], render=markdown) -> List[Path]:
    as_json, as_md = json.dumps(report, indent=1, ensure_ascii=False), render(report)
    found = leaks([as_json, as_md], sensitive)
    if found:
        raise ReportLeak(f"refused to write the report: {found} sensitive string(s) would be included")
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths = [stem.with_suffix(".json"), stem.with_suffix(".md")]
    paths[0].write_text(as_json, encoding="utf-8")
    paths[1].write_text(as_md, encoding="utf-8")
    return paths


def profile_meta(profiles: Sequence) -> Dict[str, str]:
    return {p.name: config_id(p.settings) for p in profiles}
