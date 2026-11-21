"""Compare a run with the previous one and flag regressions.

Scores are compared question by question on the questions both runs share (a paired comparison), overall and per segment.
A metric that falls by more than the threshold is a regression; so is a p95 latency that rises by more than the allowed share.
The result only fails a build when the dataset is large enough to be a gate; below that it warns, because with few questions a
difference is mostly noise.
"""
from typing import Dict, List, Optional

from app.rag.eval import metrics as m
from app.rag.eval.report import HEADLINE, SEGMENTS
from app.rag.eval.settings import EvalSettings

HIGHER_IS_BETTER = HEADLINE + ("recall@5", "recall@20", "page_coverage@10", "entity_coverage@10")
LOWER_IS_BETTER = ("duplicate_rate@10", "near_duplicate_rate@10")


def shared_scores(current: dict, previous: dict, method: str, metric: str, kind: Optional[str], value: Optional[str]):
    """(previous scores, current scores) for the questions both runs have, optionally within one segment."""
    a, b = [], []
    for qid, cur in current["per_question"].items():
        prev = previous["per_question"].get(qid)
        if not prev or method not in cur["methods"] or method not in prev["methods"]:
            continue
        if kind == "language" and cur["language"] != value or kind == "tag" and value not in cur["tags"]:
            continue
        x, y = prev["methods"][method].get(metric), cur["methods"][method].get(metric)
        if x is not None and y is not None:
            a.append(x)
            b.append(y)
    return a, b


def compare_reports(current: dict, previous: dict, settings: Optional[EvalSettings] = None) -> dict:
    settings = settings or EvalSettings.from_env()
    findings: List[dict] = []
    segments = [(None, None)] + SEGMENTS
    methods = sorted(set(current["overall"]["methods"]) & set(previous["overall"]["methods"]))
    for kind, value in segments:
        for method in methods:
            for metric in HIGHER_IS_BETTER + LOWER_IS_BETTER:
                a, b = shared_scores(current, previous, method, metric, kind, value)
                if not a:
                    continue
                diff = m.paired_difference(a, b, settings)
                worse = -diff["mean"] if metric in HIGHER_IS_BETTER else diff["mean"]
                if worse > settings.regression_drop or -worse > settings.regression_drop:
                    findings.append({"kind": "regression" if worse > 0 else "improvement", "segment": f"{kind}:{value}" if kind else "overall",
                                     "method": method, "metric": metric, "previous": sum(a) / len(a), "current": sum(b) / len(b),
                                     "delta": diff["mean"], "ci_low": diff["ci_low"], "ci_high": diff["ci_high"], "n": len(a)})
    for method in methods:
        before = previous["overall"]["methods"][method]["latency_ms"]["p95"]
        after = current["overall"]["methods"][method]["latency_ms"]["p95"]
        if before > 0 and (after - before) / before > settings.latency_rise and after - before >= settings.latency_min_rise_ms:
            findings.append({"kind": "regression", "segment": "overall", "method": method, "metric": "latency_p95_ms",
                             "previous": before, "current": after, "delta": after - before, "n": None})
    n = current["run"]["n_questions"]
    gate = n >= settings.min_questions_for_gate
    regressions = [f for f in findings if f["kind"] == "regression"]
    notes = []
    if current["run"]["dataset_hash"] != previous["run"]["dataset_hash"]:
        notes.append("the question sets differ: only questions present in both runs are compared")
    if not gate:
        notes.append(f"only {n} approved questions: regressions are warnings, not failures (the gate starts at {settings.min_questions_for_gate})")
    return {"regressions": regressions, "improvements": [f for f in findings if f["kind"] == "improvement"], "gate_active": gate,
            "exit_code": 1 if gate and regressions else 0, "notes": notes,
            "current_run": current["run"].get("id"), "previous_run": previous["run"].get("id")}


def render_comparison(result: dict) -> str:
    out = [f"# Regression comparison: run {result['current_run']} against run {result['previous_run']}", ""]
    out += [f"> {note}" for note in result["notes"]] + [""] if result["notes"] else []
    for title, key in (("Regressions", "regressions"), ("Improvements", "improvements")):
        out += [f"## {title} ({len(result[key])})", ""]
        out += ([f"- {f['segment']} / {f['method']} / {f['metric']}: {f['previous']:.3f} -> {f['current']:.3f} "
                 f"(delta {f['delta']:+.3f}" + (f", n={f['n']}" if f['n'] else "") + ")" for f in result[key]] or ["- none"]) + [""]
    out.append(f"Gate {'ACTIVE' if result['gate_active'] else 'not active'}: exit code {result['exit_code']}")
    return "\n".join(out) + "\n"
