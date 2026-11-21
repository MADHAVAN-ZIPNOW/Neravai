"""Embeds a search question with the same model, settings and normalisation as ingestion.

Ingestion embeds `passage: <section title>\\n<text>` (pipeline/embed_stage.py). The e5 models expect the matching
`query: ` prefix on the question side. The model object is shared with the embedding stage (`get_model`).
"""
from collections import OrderedDict
from threading import Lock

import numpy as np

from app.core.config import settings
from app.search.config import SearchConfigError

QUERY_PREFIX = "query: "
CACHE_SIZE = 256
_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
_lock = Lock()


def query_text(question: str) -> str:
    return f"{QUERY_PREFIX}{question.strip()}"


def _encode(text: str) -> np.ndarray:
    from app.pipeline.embed_stage import get_model  # imported late: loading torch is slow and not needed for tests

    vector = get_model().encode([text], normalize_embeddings=True, convert_to_numpy=True)[0]
    return vector.astype(np.float32)


def embed_query(question: str) -> np.ndarray:
    """Unit-length query vector. Repeated questions are served from a small in-memory cache."""
    text = query_text(question)
    with _lock:
        if text in _cache:
            _cache.move_to_end(text)
            return _cache[text]
    vector = _encode(text)
    if len(vector) != settings.embedding_dim:
        raise SearchConfigError(f"query vector has {len(vector)} dimensions, the database expects {settings.embedding_dim}")
    with _lock:
        _cache[text] = vector
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return vector
