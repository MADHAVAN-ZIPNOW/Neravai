"""Summaries of QuestionRecords: metric means and check pass rates, overall and per language, category, profile and pass.

Groups use the DATASET's language label (what a lawyer said the question is), never the language the pipeline detected: a Tamil question
the pipeline mistook for English still counts as Tamil, and the mismatch is its own check (language.detected).
Quality summaries use the "fresh" pass only; "repeat" and "probe" passes are summarised separately as cache behaviour.
"""
from collections import defaultdict
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence

from app.rag.answer_eval.records import QuestionRecord

LANGUAGES = ("english", "tamil", "mixed", "unknown")


def metric_mean(records: Sequence[QuestionRecord], name: str) -> Optional[float]:
    values = [r.metrics[name] for r in records if r.metrics.get(name) is not None]
    return round(mean(float(v) for v in values), 3) if values else None


def check_rate(records: Sequence[QuestionRecord], name: str) -> Optional[float]:
    applicable = [r.checks[name]["passed"] for r in records if name in r.checks and r.checks[name]["passed"] is not None]
    return round(sum(1 for p in applicable if p) / len(applicable), 3) if applicable else None


def names(records: Iterable[QuestionRecord], field: str) -> List[str]:
    found = set()
    for r in records:
        found.update(getattr(r, field).keys())
    return sorted(found)


def summary(records: Sequence[QuestionRecord]) -> dict:
    return {"questions": len({(r.question_id, r.profile) for r in records}), "runs": len(records),
            "passed": sum(1 for r in records if r.passed), "failed": sum(1 for r in records if not r.passed),
            "pass_rate": round(sum(1 for r in records if r.passed) / len(records), 3) if records else None,
            "metrics": {n: metric_mean(records, n) for n in names(records, "metrics")},
            "checks": {n: check_rate(records, n) for n in names(records, "checks")},
            "check_failures": {n: sum(1 for r in records if r.checks.get(n, {}).get("passed") is False) for n in names(records, "checks")},
            "errors": sum(len(r.errors) for r in records)}


def by_language(records: Sequence[QuestionRecord]) -> Dict[str, dict]:
    groups: Dict[str, List[QuestionRecord]] = defaultdict(list)
    for r in records:
        groups[r.language].append(r)
    return {lang: summary(groups[lang]) for lang in LANGUAGES if groups.get(lang)}


def by_category(records: Sequence[QuestionRecord]) -> Dict[str, dict]:
    groups: Dict[str, List[QuestionRecord]] = defaultdict(list)
    for r in records:
        for category in r.categories:
            groups[category].append(r)
    return {c: summary(rs) for c, rs in sorted(groups.items())}


def by_profile(records: Sequence[QuestionRecord]) -> Dict[str, dict]:
    groups: Dict[str, List[QuestionRecord]] = defaultdict(list)
    for r in records:
        groups[r.profile].append(r)
    return {p: summary(rs) for p, rs in groups.items()}


def fresh(records: Sequence[QuestionRecord]) -> List[QuestionRecord]:
    return [r for r in records if r.pass_name == "fresh"]
