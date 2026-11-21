"""Embedders for the evaluation corpus.

`hash`  feature hashing of words: deterministic, instant, no model. It only measures word overlap, so its "dense" results are NOT semantic
        and say nothing about real retrieval quality (it is for reproducible tests).
`e5`    the real multilingual-e5-base, with the same `passage: ` / `query: ` prefixes as ingestion and search. Still invented documents:
        a seed-document smoke test, not a real retrieval evaluation.
"""
import hashlib
from typing import Callable, Dict

import numpy as np

from app.rag.query.terms import words

DIM = 768


class HashEmbedder:
    label = "hash (lexical, not semantic)"

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(DIM, dtype=np.float32)
        for word in words(text):
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            vector[int.from_bytes(digest[:4], "big") % DIM] += 1.0 if digest[4] % 2 else -1.0
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def passage(self, text: str, section: str) -> np.ndarray:
        return self._vector(f"{section}\n{text}")

    def query(self, text: str) -> np.ndarray:
        return self._vector(text)


class E5Embedder:
    label = "multilingual-e5-base (real model, invented documents)"

    def __init__(self, model_name: str = "intfloat/multilingual-e5-base") -> None:
        from sentence_transformers import SentenceTransformer  # loaded only for the real evaluation run

        self.model = SentenceTransformer(model_name, device="cpu")
        self._cache: Dict[str, np.ndarray] = {}

    def _encode(self, text: str) -> np.ndarray:
        if text not in self._cache:
            self._cache[text] = self.model.encode([text], normalize_embeddings=True, convert_to_numpy=True)[0].astype(np.float32)
        return self._cache[text]

    def passage(self, text: str, section: str) -> np.ndarray:
        return self._encode(f"passage: {section}\n{text}")

    def query(self, text: str) -> np.ndarray:
        return self._encode(f"query: {text.strip()}")


EMBEDDERS: Dict[str, Callable[[], object]] = {"hash": HashEmbedder, "e5": E5Embedder}
