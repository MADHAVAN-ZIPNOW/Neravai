"""Regression comparison between two evaluation runs, or between two profiles of one run.

A regression is any meaningful decline from the approved baseline. It is found at three levels, and aggregates never hide the first:
1. per question and check: a check that passed in the baseline and fails now (same question version and profile) is listed by name;
2. per profile, aggregate metrics that fell (higher is better) or rose (lower is better) by more than the tolerance, per-language pass rates
   that fell, p95 latency and mean token use that rose;
3. any failing security check in the current run is always listed, whether or not the baseline failed too.
Questions whose content changed (another question_hash) are not compared; they are listed as changed.
"""
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean
from typing import Dict, List, Optional, Tuple

HIGHER_IS_BETTER = ("precision", "recall", "candidate_recall", "context_precision", "context_recall", "mrr", "completeness", "faithfulness", "answer_relevance")
LOWER_IS_BETTER = ("unsupported_claims", "blended_claims", "wrong_attribution", "duplicates", "forbidden_facts", "invented_date", "invented_amount",
                   "invented_number", "invented_party", "invented_statute", "invented_court", "invented_case_number", "claims_failing_grounding",
                   "citations_fabricated", "quotes_not_in_original", "quotes_not_in_prompt")
AREAS = (("security.unauthorized", "access_control"), ("security.forbidden", "access_control"), ("security.nonlive", "live_version"),
         ("retrieval.", "retrieval"), ("generation.", "answer_quality"), ("outcome.status", "answer_quality"), ("outcome.refusal", "refusal"),
         ("outcome.latency", "latency"), ("citation.", "citation"), ("refusal.", "refusal"), ("conflict.", "conflict"), ("language.", "language"),
         ("cache.", "cache"))
METRIC_AREAS = {"precision": "retrieval", "recall": "retrieval", "candidate_recall": "retrieval", "context_precision": "retrieval", "context_recall": "retrieval", "mrr": "retrieval",
                "duplicates": "retrieval", "claims_failing_grounding": "grounding", "faithfulness": "grounding", "unsupported_claims": "grounding",
                "citations_fabricated": "citation", "quotes_not_in_original": "citation", "quotes_not_in_prompt": "citation"}


@dataclass(frozen=True)
class Tolerances:
    metric_drop: float = 0.03  # an aggregate rate falling by more than this
    count_rise: float = 0.0  # a "lower is better" mean rising by more than this
    latency_rise: float = 0.25  # p95 latency rising by more than this share ...
    latency_min_ms: float = 500.0  # ... and by at least this many milliseconds
    token_rise: float = 0.15  # mean prompt or evidence tokens rising by more than this share ...
    token_min: float = 50.0  # ... and by at least this many tokens


def area_of(check: str) -> str:
    return next((area for prefix, area in AREAS if check.startswith(prefix)), "other")


def _key(record: dict) -> Tuple[str, str, str]:
    return record["profile"], record["question_id"], record["pass_name"]


def _p95(values: List[float]) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]


def _mean(records: List[dict], name: str) -> Optional[float]:
    values = [r["metrics"][name] for r in records if r["metrics"].get(name) is not None]
    return mean(float(v) for v in values) if values else None


def compare_records(baseline: List[dict], current: List[dict], tol: Tolerances = Tolerances()) -> dict:
    base = {_key(r): r for r in baseline}
    items: List[dict] = []
    changed, added = [], []
    for record in current:
        old = base.get(_key(record))
        if old is None:
            added.append(_key(record))
            continue
        if old["question_hash"] != record["question_hash"]:
            changed.append(_key(record))
            continue
        for name, check in record["checks"].items():
            before = old["checks"].get(name, {}).get("passed")
            if before is True and check["passed"] is False:
                items.append({"kind": "check", "area": area_of(name), "profile": record["profile"], "question_id": record["question_id"],
                              "pass": record["pass_name"], "language": record["language"], "check": name, "detail": check["detail"]})
        if record["errors"] and not old["errors"]:
            items.append({"kind": "error", "area": "errors", "profile": record["profile"], "question_id": record["question_id"],
                          "pass": record["pass_name"], "language": record["language"], "check": record["errors"][0], "detail": ""})
    removed = [list(k) for k in sorted(set(base) - {_key(r) for r in current})]
    comparable = {_key(r) for r in current} - set(changed) - set(added)
    items += _aggregates([r for r in baseline if _key(r) in comparable], [r for r in current if _key(r) in comparable], tol)
    security = [{"kind": "security_failure", "area": area_of(name), "profile": r["profile"], "question_id": r["question_id"], "pass": r["pass_name"],
                 "language": r["language"], "check": name, "detail": c["detail"]}
                for r in current for name, c in r["checks"].items() if name.startswith(("security.", "cache.no_stale")) and c["passed"] is False]
    return {"regressions": items, "security_failures": security, "regressed": bool(items or security),
            "changed_questions": [list(k) for k in changed], "added": [list(k) for k in added], "removed": removed,
            "by_area": dict(sorted(_count(items + security).items()))}


def _aggregates(baseline: List[dict], current: List[dict], tol: Tolerances) -> List[dict]:
    items: List[dict] = []
    groups: Dict[str, Tuple[List[dict], List[dict]]] = defaultdict(lambda: ([], []))
    for r in baseline:
        if r["pass_name"] == "fresh":
            groups[r["profile"]][0].append(r)
    for r in current:
        if r["pass_name"] == "fresh":
            groups[r["profile"]][1].append(r)
    for prof, (old, new) in groups.items():
        for name in HIGHER_IS_BETTER + LOWER_IS_BETTER:
            before, after = _mean(old, name), _mean(new, name)
            if before is None or after is None:
                continue
            worse = before - after > tol.metric_drop if name in HIGHER_IS_BETTER else after - before > tol.count_rise
            if worse:
                items.append(_agg(prof, METRIC_AREAS.get(name, "answer_quality"), name, before, after))
        for language in ("english", "tamil", "mixed"):
            before = _rate([r for r in old if r["language"] == language])
            after = _rate([r for r in new if r["language"] == language])
            if before is not None and after is not None and before - after > tol.metric_drop:
                items.append(_agg(prof, language, "pass_rate", before, after))
        before, after = _p95([r["latency_ms"] for r in old]), _p95([r["latency_ms"] for r in new])
        if before and after and after > before * (1 + tol.latency_rise) and after - before >= tol.latency_min_ms:
            items.append(_agg(prof, "latency", "p95_latency_ms", before, after))
        for name in ("evidence_tokens", "prompt_tokens"):
            before = mean(r[name] for r in old) if old else 0
            after = mean(r[name] for r in new) if new else 0
            if before and after > before * (1 + tol.token_rise) and after - before >= tol.token_min:
                items.append(_agg(prof, "token_budget", name, before, after))
    return items


def _rate(records: List[dict]) -> Optional[float]:
    return sum(1 for r in records if r["passed"]) / len(records) if records else None


def _agg(prof: str, area: str, name: str, before: float, after: float) -> dict:
    return {"kind": "aggregate", "area": area, "profile": prof, "question_id": "", "pass": "fresh", "language": area if area in ("tamil", "mixed") else "",
            "check": name, "detail": f"{round(before, 3)} -> {round(after, 3)}"}


def _count(items: List[dict]) -> Dict[str, int]:
    out: Dict[str, int] = defaultdict(int)
    for item in items:
        out[item["area"]] += 1
    return out


def compare_runs(baseline: dict, current: dict, tol: Tolerances = Tolerances()) -> dict:
    """Two reports (report.build). The baseline should be an APPROVED one (report.approve); an unapproved baseline is flagged."""
    result = compare_records(baseline["records"], current["records"], tol)
    result["baseline_approved"] = bool(baseline["meta"].get("approval"))
    result["same_dataset"] = baseline["meta"].get("dataset_hash") == current["meta"].get("dataset_hash")
    result["baseline_run"], result["current_run"] = baseline["meta"].get("run_id"), current["meta"].get("run_id")
    return result


def compare_profiles(report: dict, baseline_profile: str, profile: str, tol: Tolerances = Tolerances()) -> dict:
    """One run, two configurations: `profile` judged against `baseline_profile` (for example a3_a4_a5 against a3_a4)."""
    def renamed(name: str) -> List[dict]:
        return [{**r, "profile": "compared"} for r in report["records"] if r["profile"] == name and r["pass_name"] == "fresh"]
    result = compare_records(renamed(baseline_profile), renamed(profile), tol)
    result["baseline_profile"], result["profile"] = baseline_profile, profile
    return result
