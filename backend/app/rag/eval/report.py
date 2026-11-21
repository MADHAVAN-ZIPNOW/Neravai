"""Turns scored questions into a report: overall and per segment, with sample sizes and 95% intervals, in JSON and Markdown.

The report holds question ids, numbers and chunk ids only. It never contains a question, a chunk text or a document name.
Below the gate size every report carries a "Directional" banner.
"""
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Sequence

from app.rag.eval import metrics as m
from app.rag.eval.golden import TAGS
from app.rag.eval.runner import FUSION, MethodResult, QuestionResult
from app.rag.eval.settings import DIRECTIONAL_BANNER, EvalSettings

SCORE_METRICS = ("recall@5", "recall@10", "recall@20", "precision@5", "precision@10", "mrr", "ndcg@10", "hit_rate@10",
                 "page_coverage@10", "entity_coverage@10", "duplicate_rate@10", "near_duplicate_rate@10")
HEADLINE = ("recall@10", "precision@5", "mrr", "ndcg@10", "hit_rate@10")
SEGMENTS = [("language", "english"), ("language", "tamil"), ("language", "mixed")] + [("tag", t) for t in TAGS]
SEGMENT_TITLES = {"case_number": "Case-number lookup", "date": "Date / time queries", "party_judge": "Party / judge queries",
                  "statute": "Statute queries", "filtered": "Metadata-filtered queries", "duplicate_heavy": "Duplicate-heavy queries",
                  "english": "English", "tamil": "Tamil", "mixed": "Mixed Tamil-English"}


def in_segment(result: QuestionResult, kind: str, value: str) -> bool:
    return result.language == value if kind == "language" else value in result.tags


def method_summary(results: Sequence[QuestionResult], method: str, settings: EvalSettings) -> Optional[dict]:
    rows = [r.methods[method] for r in results if method in r.methods and not r.methods[method].error]
    if not rows:
        return None
    summary: Dict[str, dict] = {}
    for name in SCORE_METRICS:
        values = [row.metrics[name] for row in rows if row.metrics.get(name) is not None]
        if values:
            summary[name] = m.mean_with_interval(values, settings)
    latencies = [row.latency_ms for row in rows]
    summary["latency_ms"] = {"p50": m.percentile(latencies, 50), "p95": m.percentile(latencies, 95), "n": len(latencies)}
    summary["errors"] = sum(1 for r in results if method in r.methods and r.methods[method].error)
    return summary


def contribution_summary(results: Sequence[QuestionResult]) -> Dict[str, dict]:
    totals: Dict[str, dict] = defaultdict(lambda: {"supplied": 0, "unique": 0, "recall10_loss": [], "questions": 0})
    for r in results:
        for method, info in r.contribution.items():
            t = totals[method]
            t["supplied"] += info["supplied"]
            t["unique"] += info["unique"]
            t["questions"] += 1
            if "recall10_loss" in info:
                t["recall10_loss"].append(info["recall10_loss"])
    return {name: {"supplied": t["supplied"], "unique": t["unique"], "questions": t["questions"],
                   "mean_recall10_loss_without": (sum(t["recall10_loss"]) / len(t["recall10_loss"])) if t["recall10_loss"] else None}
            for name, t in totals.items()}


def summarise(results: Sequence[QuestionResult], settings: EvalSettings) -> dict:
    methods = sorted({name for r in results for name in r.methods}, key=lambda n: (n == FUSION, n))
    return {"n": len(results), "methods": {n: s for n in methods if (s := method_summary(results, n, settings))},
            "contribution": contribution_summary(results)}


def build_report(results: List[QuestionResult], meta: dict, settings: Optional[EvalSettings] = None) -> dict:
    settings = settings or EvalSettings.from_env()
    evaluated = [r for r in results if r.status == "evaluated"]
    excluded = [r for r in results if r.status != "evaluated"]
    n = len(evaluated)
    run = {**meta, "n_questions": n, "n_excluded": len(excluded), "directional": n < settings.min_questions_for_gate,
           "banner": DIRECTIONAL_BANNER if n < settings.min_questions_for_gate else None,
           "config": {**meta.get("config", {}), "top_k": settings.top_k, "bootstrap_samples": settings.bootstrap_samples}}
    segments = {f"{kind}:{value}": summarise(subset, settings) for kind, value in SEGMENTS
                if (subset := [r for r in evaluated if in_segment(r, kind, value)])}
    failures = {method: sorted(r.question_id for r in evaluated if method in r.methods and not r.methods[method].error
                               and r.methods[method].metrics.get("recall@10") == 0.0) for method in {k for r in evaluated for k in r.methods}}
    return {
        "run": run, "overall": summarise(evaluated, settings), "segments": segments,
        "excluded": [{"question_id": r.question_id, "reason": r.reason} for r in excluded],
        "stale_labels": {r.question_id: r.stale_labels for r in evaluated if r.stale_labels},
        "failures": failures,
        "per_question": {r.question_id: {"language": r.language, "tags": r.tags, "methods": {
            name: mr.metrics for name, mr in r.methods.items() if not mr.error}} for r in evaluated},
    }


def result_rows(results: Iterable[QuestionResult]) -> List[dict]:
    """The rows stored in eval_run_results (ids and numbers only)."""
    return [{"question_id": r.question_id, "method": name, "ranked_chunk_ids": mr.ranked, "metrics": mr.metrics,
             "latency_ms": mr.latency_ms, "error": mr.error} for r in results for name, mr in r.methods.items()]


def fmt(stat: Optional[dict]) -> str:
    return "n/a" if not stat else f"{stat['mean']:.3f} [{stat['ci_low']:.2f}-{stat['ci_high']:.2f}]"


def methods_table(summary: dict) -> List[str]:
    lines = ["| method | " + " | ".join(HEADLINE) + " | p50 ms | p95 ms | errors |", "|---|" + "---|" * (len(HEADLINE) + 3)]
    for method, s in summary["methods"].items():
        lines.append(f"| {method} | " + " | ".join(fmt(s.get(name)) for name in HEADLINE)
                     + f" | {s['latency_ms']['p50']:.0f} | {s['latency_ms']['p95']:.0f} | {s['errors']} |")
    return lines


def render_markdown(report: dict) -> str:
    run = report["run"]
    out = [f"# Retrieval evaluation report: {run.get('label') or 'run'}", ""]
    if run.get("banner"):
        out += [f"> **{run['banner']}** ({run['n_questions']} approved questions; interval = bootstrap 95%)", ""]
    out += [f"- questions evaluated: {run['n_questions']}, excluded: {run['n_excluded']}", f"- dataset: `{run['dataset_hash']}`, "
            f"embedding tag: `{run.get('embedding_tag')}`, commit: `{run.get('git_commit')}`", "", "## Overall", ""]
    out += methods_table(report["overall"]) + ["", "Each cell is the mean [95% interval]. Latency is per query."]
    out += ["", "### Extra metrics (fusion)", ""]
    fused = report["overall"]["methods"].get(FUSION, {})
    out += [f"- {name}: {fmt(fused.get(name))}" for name in ("recall@5", "recall@20", "precision@10", "page_coverage@10",
                                                                "entity_coverage@10", "duplicate_rate@10", "near_duplicate_rate@10")]
    out += ["", "### What each method adds to the fusion", "", "| method | relevant top-10 chunks supplied | supplied by it alone | recall@10 lost without it |", "|---|---|---|---|"]
    for name, c in report["overall"]["contribution"].items():
        loss = "n/a" if c["mean_recall10_loss_without"] is None else f"{c['mean_recall10_loss_without']:.3f}"
        out.append(f"| {name} | {c['supplied']} | {c['unique']} | {loss} |")
    for key, summary in report["segments"].items():
        title = SEGMENT_TITLES.get(key.split(":")[1], key)
        out += ["", f"## {title} ({summary['n']} questions)", ""] + methods_table(summary)
    if report["excluded"]:
        out += ["", "## Excluded questions", ""] + [f"- {e['question_id']}: {e['reason']}" for e in report["excluded"]]
    if report["stale_labels"]:
        out += ["", "## Stale labels (left out of the scores)", ""] + [
            f"- {qid}: " + "; ".join(f"label {s['label']} ({s['reason']})" for s in labels) for qid, labels in report["stale_labels"].items()]
    out += ["", "## Questions with no relevant chunk in the top 10 (by method)", ""]
    out += [f"- {method}: {', '.join(ids) if ids else 'none'}" for method, ids in sorted(report["failures"].items())]
    return "\n".join(out) + "\n"
