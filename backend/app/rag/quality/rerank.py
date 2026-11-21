"""Rerankers: score (question, chunk) pairs. All local: no text leaves the machine. Nothing here logs text.

cross-encoder  sentence_transformers.CrossEncoder on a local model folder (mmarco-mMiniLMv2-L12-H384-v1 or bge-reranker-v2-m3), CPU,
               loaded once on first use; inputs cut to 512 tokens by the model
heuristic      question content words and numbers found in the chunk (no model), a cheap baseline for the comparison
"""
import threading
from typing import List, Protocol, Sequence

from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import number_runs


class Reranker(Protocol):
    name: str

    def scores(self, question: str, texts: Sequence[str]) -> List[float]: ...


class HeuristicReranker:
    name = "heuristic"

    def scores(self, question: str, texts: Sequence[str]) -> List[float]:
        terms, numbers = content_terms(question), number_runs(question)
        return [coverage(terms, t) + (0.5 if numbers and numbers <= number_runs(t) else 0.0) for t in texts]


class CrossEncoderReranker:
    _models: dict = {}
    _lock = threading.Lock()

    def __init__(self, model_path: str) -> None:
        self.model_path = model_path
        self.name = "cross-encoder:" + model_path.rstrip("/").rsplit("/", 1)[-1]

    def _model(self):
        with self._lock:
            if self.model_path not in self._models:
                from sentence_transformers import CrossEncoder  # loaded only when the reranker is really used
                self._models[self.model_path] = CrossEncoder(self.model_path, device="cpu", max_length=512)
            return self._models[self.model_path]

    def warm(self) -> None:
        self._model()

    def scores(self, question: str, texts: Sequence[str]) -> List[float]:
        if not texts:
            return []
        return [float(s) for s in self._model().predict([(question, t) for t in texts], batch_size=8, show_progress_bar=False)]


def reranker_for(model: str) -> Reranker:
    return HeuristicReranker() if model == "heuristic" else CrossEncoderReranker(model)
