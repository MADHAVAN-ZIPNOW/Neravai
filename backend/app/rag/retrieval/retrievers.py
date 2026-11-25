"""Retriever adapters over the existing search functions. A retriever only searches: timeouts, retries, breakers and fallback belong to the
orchestrator. Every call receives the plan's filters, which always carry the access scope, and the existing SQL adds the live-version and
live-tag conditions, so a retriever cannot return a staged, superseded or unauthorised chunk.

Registered here: dense, bm25, metadata_dense, metadata_bm25. ColBERT and multi-vector are implemented in app/search but are deliberately
not registered (they stay off); a plan that names them gets a "skipped: NotRegistered" run, not a failure.
"""
import logging
import threading
from typing import Any, Callable, Dict, List, Optional, Protocol

from app.rag.retrieval.resilience import CircuitBreaker, DependencyFailure
from app.search.dense import dense_search
from app.search.filters import SearchFilters
from app.search.query_embedder import embed_query
from app.search.sparse import sparse_search

logger = logging.getLogger("rag.retrieval")


class Retriever(Protocol):
    method: str

    def search(self, conn: Any, query: str, filters: SearchFilters, top_k: int, vector: "QueryVector") -> List[dict]: ...


class DependencyUnavailable(Exception):
    """A dependency's circuit breaker is open: the call was not even tried."""


class QueryVector:
    """The query embedding, computed at most once however many dense searches need it, shared between threads, behind the embedding breaker.
    The outcome (value or error) is remembered, so a failing model is tried once per request, not once per search."""

    def __init__(self, text: str, embed: Callable[[str], Any], breaker: Optional[CircuitBreaker] = None) -> None:
        self._text, self._embed, self._breaker = text, embed, breaker
        self._lock = threading.Lock()
        self._done = False
        self._value: Any = None
        self._error: Optional[BaseException] = None

    def get(self) -> Any:
        with self._lock:
            if not self._done:
                try:
                    if self._breaker is not None and not self._breaker.allow():
                        raise DependencyUnavailable("embedding circuit is open")
                    self._value = self._embed(self._text)
                    if self._breaker is not None:
                        self._breaker.record_success()
                except Exception as error:  # noqa: BLE001 - remembered and re-raised to every caller
                    self._error = error
                    if self._breaker is not None and not isinstance(error, DependencyUnavailable):
                        self._breaker.record_failure(type(error).__name__)
                self._done = True
            if self._error is not None:
                raise self._error
            return self._value


class DenseRetriever:
    def __init__(self, method: str = "dense") -> None:
        self.method = method

    def search(self, conn: Any, query: str, filters: SearchFilters, top_k: int, vector: QueryVector) -> List[dict]:
        try:
            embedding = vector.get()
        except Exception as error:  # noqa: BLE001
            raise DependencyFailure("embedding", type(error).__name__) from error
        return dense_search(conn, embedding, filters, top_k)


class SparseRetriever:
    def __init__(self, method: str = "bm25") -> None:
        self.method = method

    def search(self, conn: Any, query: str, filters: SearchFilters, top_k: int, vector: QueryVector) -> List[dict]:
        return sparse_search(conn, query, filters, top_k)


class KgRetriever:
    """The knowledge graph as one more ranked list of CHUNK IDS with a score. Only ids and scores leave this adapter: the fusion stage reloads the
    chunk from PostgreSQL with its live-version, embedding-tag and access checks. Planned only when KG_ENABLED=1. A graph failure (down, slow,
    breaker open, bad settings) is absorbed by the searcher and becomes an empty list, so normal RAG carries on unchanged."""
    method = "kg"
    _lock = threading.Lock()
    _searcher = None

    @classmethod
    def searcher(cls, config: Any) -> Any:
        from app.kg.search import KgSearcher
        with cls._lock:
            if cls._searcher is None:
                breaker = CircuitBreaker("kg", config.breaker_failure_threshold, 60.0, config.breaker_reset_seconds)
                cls._searcher = KgSearcher(breaker=breaker)
            return cls._searcher

    def search(self, conn: Any, query: str, filters: SearchFilters, top_k: int, vector: "QueryVector") -> List[dict]:
        from app.kg import settings as kg_settings
        try:
            config = kg_settings.load()
        except kg_settings.KgSettingsError:
            return []
        if not config.enabled:
            return []
        result = self.searcher(config).search(conn, query, filters.access)
        for code in result.warnings:
            logger.info("rag.kg warning=%s mode=%s", code, result.search_mode)
        return [{"chunk_id": c.chunk_id, "score": c.score} for c in result.chunks][:top_k]


def default_retrievers() -> Dict[str, Retriever]:
    return {r.method: r for r in (DenseRetriever("dense"), SparseRetriever("bm25"),
                                  DenseRetriever("metadata_dense"), SparseRetriever("metadata_bm25"), KgRetriever())}


def default_embed(text: str) -> Any:
    return embed_query(text)
