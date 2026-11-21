"""A synthetic fixture that proves the evaluation harness works: right scores, a planted regression flagged, reports free of text.

The data is invented and the numbers say nothing about real retrieval quality; they are never reported as quality. Used by
`python -m app.rag.eval ci` and by the tests. No database and no model.
"""
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from app.rag.eval.compare import compare_reports
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel, dataset_hash
from app.rag.eval.labels import Resolution
from app.rag.eval.report import build_report, render_markdown
from app.rag.eval.runner import EvalRunner
from app.rag.eval.settings import EvalSettings
from app.search.fusion import reciprocal_rank_fusion

REVIEWED = datetime(2026, 1, 1, tzinfo=timezone.utc)
LANGUAGES = ["english"] * 6 + ["tamil"] * 4 + ["mixed"] * 2


def questions() -> List[GoldenQuestion]:
    return [GoldenQuestion(
        question_id=f"S-{i:02d}", question=f"synthetic question number {i}", language=lang, intent="factual",
        tags=["case_number"] if i % 3 == 0 else [], review_status="approved", reviewer="selftest", reviewed_at=REVIEWED,
        labels=[RelevanceLabel(document_key=f"doc-{i}", page_start=1, page_end=1)]) for i, lang in enumerate(LANGUAGES, start=1)]


def relevant_chunk(i: int) -> int:
    return 100_000 + i  # far from the filler ids (i * 100 + n), so a relevant id never appears twice in one list


def hit(chunk_id: int, document_key: str = "doc-x") -> dict:
    return {"chunk_id": chunk_id, "document_id": chunk_id, "document_key": document_key, "start_page": 1, "end_page": 1,
            "content": f"synthetic chunk {chunk_id}", "metadata": {}, "score": 1.0}


class SyntheticBackend:
    """Returns the relevant chunk at rank 1, or (degraded) at rank 15 for dense search, with other chunks in between."""

    def __init__(self, degraded: bool = False) -> None:
        self.degraded = degraded

    def methods_for(self, question: GoldenQuestion) -> List[str]:
        return ["dense", "bm25"]

    def search(self, question: GoldenQuestion, method: str, top_k: int) -> List[dict]:
        i = int(question.question_id.split("-")[1])
        filler = [hit(i * 100 + n) for n in range(top_k)]
        relevant = hit(relevant_chunk(i), f"doc-{i}")
        if method == "dense" and self.degraded:
            return (filler[:14] + [relevant] + filler[14:])[:top_k]
        return [relevant] + filler[:top_k - 1]

    def fuse(self, lists: Dict[str, List[dict]], top_k: int) -> List[dict]:
        fused = reciprocal_rank_fusion(lists.get("dense", []), lists.get("bm25", []), top_k)
        return [{**h, "score": h["rrf_score"]} for h in fused]


def resolver(_conn, question: GoldenQuestion) -> Resolution:
    i = int(question.question_id.split("-")[1])
    return Resolution(relevance={relevant_chunk(i): 2}, required_pages={(f"doc-{i}", 1)})


def run(degraded: bool, label: str) -> dict:
    settings = EvalSettings(min_questions_for_gate=100)
    qs = questions()
    results = EvalRunner(None, SyntheticBackend(degraded), settings, resolver).run(qs)
    meta = {"label": label, "dataset_hash": dataset_hash(qs), "embedding_tag": "synthetic", "git_commit": "selftest"}
    return build_report(results, meta, settings)


def run_selftest() -> Tuple[bool, List[str]]:
    """(ok, messages). Checks the scores, the regression flag, the directional banner and that no text reaches a report."""
    good, bad = run(False, "good"), run(True, "degraded")
    good["run"]["id"], bad["run"]["id"] = 1, 2
    problems: List[str] = []
    dense_good = good["overall"]["methods"]["dense"]["recall@10"]["mean"]
    dense_bad = bad["overall"]["methods"]["dense"]["recall@10"]["mean"]
    if dense_good != 1.0:
        problems.append(f"good dense recall@10 should be 1.0, got {dense_good}")
    if dense_bad != 0.0:
        problems.append(f"degraded dense recall@10 should be 0.0, got {dense_bad}")
    comparison = compare_reports(bad, good, EvalSettings())
    flagged = {(f["method"], f["metric"]) for f in comparison["regressions"]}
    if ("dense", "recall@10") not in flagged:
        problems.append("the planted regression in dense recall@10 was not flagged")
    if comparison["exit_code"] != 0 or comparison["gate_active"]:
        problems.append("with 12 questions the comparison must warn, not fail")
    if not good["run"]["directional"]:
        problems.append("a 12-question report must be labelled directional")
    markdown = render_markdown(good)
    if "synthetic question" in markdown or "synthetic chunk" in markdown:
        problems.append("a report must never contain question or chunk text")
    return not problems, problems or ["harness OK: scores, regression flag, directional banner and text-free reports all verified"]
