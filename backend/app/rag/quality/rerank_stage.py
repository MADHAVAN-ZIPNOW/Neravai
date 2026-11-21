"""Pipeline stage: rerank the top candidates (OFF by default: RAG_RERANK_ENABLED; see docs for why it stays off).

Safety rules, each enforced here and tested:
- it only REORDERS the candidates it is given (already live and in scope after fusion): the result must be a permutation of the input, or the
  prior ranking is kept; it can never add, drop or alter a chunk, so it cannot bring in an unauthorised or non-live one;
- conflicting chunks found by the sufficiency check stay pinned in front, in their original order: a reranker can never hide a conflict;
- RAG_QUALITY_RERANK_TIMEOUT_MS bounds the call; a timeout, an error, an open circuit breaker or an invalid score list (wrong length, not a finite
  number) all fall back to the prior ranking and mark the answer degraded. Only counts and codes are traced.
"""
import math
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import List, Optional, Sequence

from app.rag.models import Candidate, RagContext
from app.rag.quality.ordering import pin_order
from app.rag.quality.rerank import Reranker, reranker_for
from app.rag.retrieval.resilience import BreakerRegistry
from app.rag.settings import RagSettings



def valid_scores(scores: Optional[Sequence[float]], expected: int) -> bool:
    return scores is not None and len(scores) == expected and all(isinstance(s, (int, float)) and math.isfinite(s) for s in scores)


def reorder(head: Sequence[Candidate], scores: Sequence[float], pinned: Sequence[int]) -> List[Candidate]:
    pinned_first = [c for c in head if c.chunk_id in pinned]
    position = {c.chunk_id: i for i, c in enumerate(head)}
    ranked = sorted((c for c in head if c.chunk_id not in pinned), key=lambda c: -scores[position[c.chunk_id]])  # stable for ties
    return pinned_first + ranked


class RerankStage:
    name = "rerank"
    required = False

    def __init__(self, settings: RagSettings, breakers: BreakerRegistry, reranker: Optional[Reranker] = None) -> None:
        self.settings, self.breakers = settings, breakers
        self.reranker = reranker or reranker_for(settings.quality.rerank_model)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-rerank")  # one call at a time; a stuck one only delays its own stage
        if settings.rerank_enabled and hasattr(self.reranker, "warm"):
            self.executor.submit(self.reranker.warm)  # load the model in the background: until then requests time out and keep the prior order

    def enabled(self, settings: RagSettings) -> bool:
        return settings.rerank_enabled

    def run(self, ctx: RagContext) -> RagContext:
        q = self.settings.quality
        head, tail = list(ctx.candidates[:q.rerank_top_n]), list(ctx.candidates[q.rerank_top_n:])
        if len(head) < 2:
            return ctx
        breaker = self.breakers.get("rerank")
        if not breaker.allow():
            return self._fallback(ctx, "circuit_open")
        texts = [c.content[:q.rerank_max_chars] for c in head]
        try:
            scores = self.executor.submit(self.reranker.scores, ctx.request.question, texts).result(timeout=q.rerank_timeout_ms / 1000)
        except FutureTimeout:
            breaker.record_failure("timeout")
            return self._fallback(ctx, "timeout")
        except Exception as error:  # noqa: BLE001 - a failing reranker must never change the answer: the prior ranking stands
            breaker.record_failure(type(error).__name__)
            return self._fallback(ctx, type(error).__name__)
        if not valid_scores(scores, len(head)):
            breaker.record_failure("invalid")
            return self._fallback(ctx, "invalid_scores")
        ordered = reorder(head, scores, ctx.sufficiency.conflicting_chunk_ids if ctx.sufficiency else ())
        if sorted(c.chunk_id for c in ordered) != sorted(c.chunk_id for c in head):
            return self._fallback(ctx, "not_a_permutation")
        breaker.record_success()
        return ctx.but(candidates=pin_order(ordered + tail))

    def _fallback(self, ctx: RagContext, code: str) -> RagContext:
        return ctx.degrade(f"rerank:{code}")

    def describe(self, ctx: RagContext) -> str:
        reasons = [r for r in ctx.degraded_reasons if r.startswith("rerank:")]
        return f"model={self.reranker.name} fallback={reasons[-1].split(':', 1)[1] if reasons else '-'}"
