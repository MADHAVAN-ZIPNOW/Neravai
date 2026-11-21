"""Runs approved golden questions through every method and through fusion, and scores each ranked list.

Per question: resolve the stable labels to live chunk ids, run each search method (timed, an error is recorded and the run goes on),
fuse the lists, score every list, and measure what each method adds to the fusion. Questions whose labels no longer resolve are
excluded and counted, never scored as misses. Only chunk ids and numbers leave this module, no question or chunk text.
"""
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from app.rag.eval import metrics as m
from app.rag.eval.backend import RetrievalBackend
from app.rag.eval.golden import GoldenQuestion
from app.rag.eval.labels import Resolution, resolve
from app.rag.eval.settings import EvalSettings

logger = logging.getLogger("rag.eval")
FUSION = "rrf"


@dataclass
class MethodResult:
    ranked: List[int] = field(default_factory=list)
    hits: List[dict] = field(default_factory=list)
    metrics: Dict[str, Optional[float]] = field(default_factory=dict)
    latency_ms: float = 0.0
    error: Optional[str] = None


@dataclass
class QuestionResult:
    question_id: str
    language: str
    tags: List[str]
    status: str = "evaluated"  # or "excluded"
    reason: str = ""
    stale_labels: List[dict] = field(default_factory=list)
    methods: Dict[str, MethodResult] = field(default_factory=dict)
    contribution: Dict[str, dict] = field(default_factory=dict)


def hit_texts(hits: List[dict]) -> List[str]:
    return [f"{h['content']} {json.dumps(h.get('metadata') or {}, ensure_ascii=False)}" for h in hits]


def score_list(hits: List[dict], question: GoldenQuestion, resolution: Resolution, settings: EvalSettings) -> Dict[str, Optional[float]]:
    ranked = [h["chunk_id"] for h in hits]
    scores: Dict[str, Optional[float]] = dict(m.question_metrics(ranked, resolution.relevance, settings.top_k))
    top = hits[:10]
    scores["page_coverage@10"] = m.page_coverage(resolution.required_pages, [(h["document_key"], h["start_page"], h["end_page"]) for h in top])
    scores["entity_coverage@10"] = m.entity_coverage(question.required_entities, hit_texts(top))
    duplicates = m.duplicate_rates([h["content"] for h in top], settings.near_duplicate_overlap)
    scores["duplicate_rate@10"] = duplicates["exact"]
    scores["near_duplicate_rate@10"] = duplicates["near"]
    return scores


class EvalRunner:
    def __init__(self, conn, backend: RetrievalBackend, settings: Optional[EvalSettings] = None,
                 resolver: Optional[Callable] = None) -> None:
        self.conn, self.backend = conn, backend
        self.settings = settings or EvalSettings.from_env()
        self.resolver = resolver or resolve  # tests and the self-test pass their own, so no database is needed

    def run(self, questions: List[GoldenQuestion]) -> List[QuestionResult]:
        results = [self.run_question(q) for q in questions if q.usable]
        done = sum(1 for r in results if r.status == "evaluated")
        logger.info("eval finished: %d questions evaluated, %d excluded", done, len(results) - done)
        return results

    def run_question(self, question: GoldenQuestion) -> QuestionResult:
        result = QuestionResult(question.question_id, question.language, list(question.tags))
        resolution = self.resolver(self.conn, question)
        result.stale_labels = resolution.stale
        if not resolution.evaluable:
            result.status = "excluded"
            result.reason = "all labels are stale" if question.labels else "no labels (a refusal question)"
            return result
        lists: Dict[str, List[dict]] = {}
        for method in self.backend.methods_for(question):
            outcome = self.run_method(question, method)
            result.methods[method] = outcome
            if not outcome.error:
                lists[method] = outcome.hits
        if lists:
            fused = self.timed(FUSION, lambda: self.backend.fuse(lists, self.settings.top_k))
            result.methods[FUSION] = fused
            result.contribution = self.contribution(lists, fused, resolution)
        for method_result in result.methods.values():
            if not method_result.error:
                method_result.metrics = score_list(method_result.hits, question, resolution, self.settings)
        return result

    def run_method(self, question: GoldenQuestion, method: str) -> MethodResult:
        return self.timed(method, lambda: self.backend.search(question, method, self.settings.top_k))

    def timed(self, name: str, call) -> MethodResult:
        started = time.perf_counter()
        try:
            hits = call()
            error = None
        except Exception as exc:  # noqa: BLE001 - one failing method must not stop the run; only its type is recorded
            hits, error = [], type(exc).__name__
            logger.warning("eval method %s failed: %s", name, error)
        return MethodResult(ranked=[h["chunk_id"] for h in hits], hits=hits, latency_ms=(time.perf_counter() - started) * 1000, error=error)

    def contribution(self, lists: Dict[str, List[dict]], fused: MethodResult, resolution: Resolution) -> Dict[str, dict]:
        """What each method adds to the fusion: relevant top-10 chunks it supplied, ones only it supplied, and the recall lost without it."""
        relevant = resolution.relevance
        top10 = set(fused.ranked[:10]) & set(relevant)
        full = m.recall_at_k(fused.ranked, relevant, 10)
        found_by = {name: {h["chunk_id"] for h in hits[:self.settings.top_k]} & top10 for name, hits in lists.items()}
        analysis: Dict[str, dict] = {}
        for name in lists:
            others = set().union(*(found_by[n] for n in lists if n != name)) if len(lists) > 1 else set()
            analysis[name] = {"supplied": len(found_by[name]), "unique": len(found_by[name] - others), "relevant_in_top10": len(top10)}
            if len(lists) > 1:
                without = self.timed("ablation", lambda: self.backend.fuse({n: h for n, h in lists.items() if n != name}, self.settings.top_k))
                analysis[name]["recall10_loss"] = full - m.recall_at_k(without.ranked, relevant, 10)
        return analysis
