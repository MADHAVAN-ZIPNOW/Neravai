"""Fakes for the retrieval tests: retrievers that can be slow or fail on demand, a clock for breakers, connections that record what is set on them."""
import contextlib
import dataclasses
import threading
import time
from typing import Any, List, Optional

from app.rag.models import PlannedQuery, RagContext, RagRequest, RetrievalPlan, UserScope
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.retrieval.resilience import BreakerRegistry
from app.rag.settings import RagSettings
from app.search.access import UNRESTRICTED
from app.search.filters import SearchFilters

QUESTION = "confidential question about the Rajan dispute"


def hit(chunk_id: int, document_id: int = 1, score: float = 1.0) -> dict:
    return {"chunk_id": chunk_id, "document_id": document_id, "document_version_id": document_id * 10, "content": f"text of chunk {chunk_id}",
            "metadata": {}, "start_page": 1, "end_page": 1, "section_title": None, "paragraph_numbers": [], "score": score}


class FakeRetriever:
    """A retriever for tests. `script` is consumed one entry per call: an exception is raised, anything else is ignored (the call succeeds)."""

    def __init__(self, method: str, hits: Optional[List[dict]] = None, delay: float = 0.0, script: Optional[list] = None) -> None:
        self.method, self.hits, self.delay, self.script = method, hits if hits is not None else [hit(1)], delay, list(script or [])
        self.calls: List[dict] = []
        self._lock = threading.Lock()

    def search(self, conn: Any, query: str, filters: SearchFilters, top_k: int, vector: Any) -> List[dict]:
        with self._lock:
            self.calls.append({"query": query, "filters": filters, "top_k": top_k, "conn": conn})
            step = self.script.pop(0) if self.script else None
        if self.delay:
            time.sleep(self.delay)
        if isinstance(step, BaseException):
            raise step
        return list(self.hits)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class NullConnections:
    @contextlib.contextmanager
    def connection(self):
        yield None


class FakeConnection:
    def __init__(self) -> None:
        self.executed: List[tuple] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))


class RecordingConnections:
    def __init__(self) -> None:
        self.connections: List[FakeConnection] = []

    @contextlib.contextmanager
    def connection(self):
        conn = FakeConnection()
        self.connections.append(conn)
        yield conn


def context(access=UNRESTRICTED, filters: Optional[dict] = None, question: str = QUESTION) -> RagContext:
    return RagContext(request=RagRequest(question=question, filters=filters or {}), scope=UserScope(username="asha", role="viewer", access=access))


def plan(methods=("dense", "bm25"), access=UNRESTRICTED, metadata: Optional[SearchFilters] = None, top_k: int = 10, text: str = QUESTION) -> RetrievalPlan:
    if metadata is not None and metadata.access is None:
        metadata = dataclasses.replace(metadata, access=access)  # a real planner gives both the same scope
    return RetrievalPlan(queries=(PlannedQuery(query_id="q0", text=text),), methods=tuple(methods), top_k=top_k,
                         hard_filters=SearchFilters(access=access), metadata_filters=metadata)


def settings(**changes: Any) -> RagSettings:
    base = {"search_timeout_ms": 400, "retrieval_deadline_ms": 1000, "total_retrieval_budget_ms": 1000, "retry_max": 1, "retry_base_ms": 50}
    return RagSettings(**{**base, **changes})


def orchestrator(retrievers: dict, config: Optional[RagSettings] = None, connections: Any = None, embed: Any = None, breaker_clock: Any = None,
                 sleep: Any = None, rng: Any = None, sink: Any = None) -> ConcurrentOrchestrator:
    config = config or settings()
    kwargs: dict = {"retrievers": retrievers, "connections": connections or NullConnections(), "embed": embed or (lambda text: [0.0]),
                    "breakers": BreakerRegistry(config, clock=breaker_clock) if breaker_clock else None, "rng": rng, "sink": sink or (lambda t, r: None)}
    if sleep is not None:
        kwargs["sleep"] = sleep
    return ConcurrentOrchestrator(config, **{k: v for k, v in kwargs.items() if v is not None})
