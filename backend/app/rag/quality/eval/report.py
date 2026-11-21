"""Aggregates scenario results per configuration and per category, and writes the Markdown and JSON report. Counts and chunk keys of the
invented corpus only: no question, chunk or answer text is written."""
import json
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from typing import Dict, List

from app.rag.quality.eval.metrics import ScenarioResult
from app.rag.quality.eval.scenarios import CATEGORIES

LEVELS = ("unit/integration tests: pass/fail checks of each rule (pytest)",
          "seed-document smoke test: THIS report (invented corpus, author labels)",
          "real retrieval evaluation: not run (needs real documents with approved labels)",
          "lawyer-approved golden-question evaluation: not run (no approved questions yet)")
COLUMNS = ("precision", "relevant_recall", "required_missing", "irrelevant", "duplicates", "documents", "sections", "sources", "evidence_tokens",
           "blending_risk", "forbidden", "retrieval_calls", "latency_ms")
ANSWER_COLUMNS = ("refusal_correct", "answer_complete", "citations", "citations_relevant", "exact_quotes", "blended_claims")


def summarize(results: List[ScenarioResult]) -> Dict[str, float]:
    row: Dict[str, float] = {c: round(mean(float(getattr(r, c)) for r in results), 3) for c in COLUMNS + ANSWER_COLUMNS}
    conflicts = [r.conflict_present for r in results if r.conflict_present is not None]
    row["conflict_present"] = round(mean(float(c) for c in conflicts), 3) if conflicts else None
    row["required_found_rate"] = round(sum(r.required_found for r in results) / max(1, sum(r.required_found + r.required_missing for r in results)), 3)
    row["exact_quote_rate"] = round(sum(r.exact_quotes for r in results) / max(1, sum(r.quotes for r in results)), 3)
    row["scenarios"] = len(results)
    return row


def by_category(results: List[ScenarioResult]) -> Dict[str, Dict[str, float]]:
    return {c: summarize([r for r in results if c in r.tags]) for c in CATEGORIES if any(c in r.tags for r in results)}


def build(run: dict) -> dict:
    return {"meta": run["meta"], "levels": LEVELS,
            "configs": {name: {"overall": summarize(rs), "categories": by_category(rs), "scenarios": [asdict(r) for r in rs]}
                        for name, rs in run["results"].items()}}


def markdown(report: dict) -> str:
    meta = report["meta"]
    out = ["# Retrieval-quality evaluation (A5)", "", f"**Level: {meta['level']}.**", "",
           f"Embedder: {meta['embedder']}. Answer model: {meta['model']}. Token counter: {meta['token_counter']}. Scenarios: {meta['scenarios']}. "
           f"Evidence cap: {meta.get('evidence_cap')} sources (tighter than production, to make selection matter on a tiny corpus).", "",
           "Evaluation levels:", ""] + [f"- {level}" for level in report["levels"]] + ["", "## Overall", ""]
    head = ("config",) + COLUMNS + ("required_found_rate", "conflict_present") + ANSWER_COLUMNS + ("exact_quote_rate",)
    out += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, data in report["configs"].items():
        o = data["overall"]
        out.append("| " + " | ".join([name] + [str(o.get(c)) for c in head[1:]]) + " |")
    for category in CATEGORIES:
        rows = [(name, data["categories"][category]) for name, data in report["configs"].items() if category in data["categories"]]
        if not rows:
            continue
        out += ["", f"## {category}", "", "| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, o in rows:
            out.append(f"| {name} | {o['precision']} | {o['relevant_recall']} | {o['required_found_rate']} | {o['duplicates']} | {o['evidence_tokens']} | "
                       f"{o['blending_risk']} | {o['conflict_present']} | {o['refusal_correct']} | {o['answer_complete']} | {o['latency_ms']} |")
    return "\n".join(out) + "\n"


def write(report: dict, stem: Path) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    stem.with_suffix(".json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
