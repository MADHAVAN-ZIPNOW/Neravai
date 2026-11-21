"""Request tracing (A6): one trace per answer request, one span per stage and per important step inside a stage.

A span records its name, start and end, duration, status (success, failure, skipped, timeout, cache_hit, cache_miss), an error type code and
safe attributes (see safe.py: numbers, codes, the user name and role, never text). Spans nest through a context variable, so a stage only
writes `with span("rag.verify.grounding"):` and the span lands under the current one. Outside an active trace (or with tracing off) every
call is a cheap no-op, which is also what happens in worker threads. When the trace ends it is exported: one JSON line on the `rag.trace`
logger and an in-memory ring buffer for the admin trace view. A failing exporter never affects the answer.
"""
import contextvars
import logging
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence

from app.rag.observability.safe import CODE, clean

logger = logging.getLogger("rag.trace")
STATUSES = ("success", "failure", "skipped", "timeout", "cache_hit", "cache_miss")


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def status_for_error(error_type: Optional[str]) -> str:
    return "timeout" if error_type and "timeout" in error_type.lower() else "failure"


@dataclass
class Span:
    name: str
    span_id: str
    parent_id: Optional[str]
    start_ms: float
    end_ms: Optional[float] = None
    status: str = "success"
    error_type: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    trace: Optional["Trace"] = field(default=None, repr=False)

    def set(self, **attributes: Any) -> "Span":
        """Add attributes (dots in names are written as double underscores: rag__cache__name -> rag.cache.name)."""
        named = {key.replace("__", "."): value for key, value in attributes.items()}
        self.set_attributes(named)
        return self

    def set_attributes(self, attributes: Dict[str, Any]) -> None:
        kept, rejected = clean(attributes)
        self.attributes.update(kept)
        if self.trace is not None:
            self.trace.rejected += rejected

    def mark(self, status: str, error_type: Optional[str] = None) -> "Span":
        if status not in STATUSES:
            status = "failure"
        self.status = status
        if error_type is not None:
            ok = bool(CODE.match(error_type))
            self.error_type = error_type if ok else "invalid_error_code"
            if not ok and self.trace is not None:
                self.trace.rejected += 1
        return self

    @property
    def duration_ms(self) -> float:
        return round((self.end_ms or self.start_ms) - self.start_ms, 3)

    def export(self) -> Dict[str, Any]:
        return {"name": self.name, "span_id": self.span_id, "parent_id": self.parent_id, "start_ms": round(self.start_ms, 3),
                "duration_ms": self.duration_ms, "status": self.status, "error_type": self.error_type, "attributes": dict(self.attributes)}


class NullSpan(Span):
    """What callers get with no active trace: accepts everything, records nothing."""

    def __init__(self) -> None:
        super().__init__(name="null", span_id="", parent_id=None, start_ms=0.0)

    def set_attributes(self, attributes: Dict[str, Any]) -> None:
        return None

    def mark(self, status: str, error_type: Optional[str] = None) -> "Span":
        return self


@dataclass
class Trace:
    trace_id: str
    request_id: str
    spans: List[Span] = field(default_factory=list)
    rejected: int = 0  # attributes refused by the allow-list: must stay 0

    def root(self) -> Optional[Span]:
        return self.spans[0] if self.spans else None

    def names(self) -> List[str]:
        return [s.name for s in self.spans]

    def export(self) -> Dict[str, Any]:
        root = self.root()
        return {"trace_id": self.trace_id, "request_id": self.request_id, "status": root.status if root else "success",
                "duration_ms": root.duration_ms if root else 0.0, "rejected_attributes": self.rejected, "spans": [s.export() for s in self.spans]}


_ACTIVE: contextvars.ContextVar = contextvars.ContextVar("rag_trace", default=None)  # (trace, current span id, tracer)


def _now_ms() -> float:
    return time.time() * 1000


def current_trace() -> Optional[Trace]:
    active = _ACTIVE.get()
    return active[0] if active else None


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Span]:
    """A child span of the current one. An exception marks it failure/timeout with the error type and is re-raised."""
    active = _ACTIVE.get()
    if not active:
        yield NullSpan()
        return
    trace, parent, tracer = active
    current = _open(trace, name, parent, attributes)
    token = _ACTIVE.set((trace, current.span_id, tracer))
    try:
        yield current
    except BaseException as error:
        if current.status == "success":  # keep a more precise status set inside the span (for example "timeout")
            current.mark(status_for_error(type(error).__name__), type(error).__name__)
        raise
    finally:
        current.end_ms = _now_ms()
        _ACTIVE.reset(token)


def record_span(name: str, duration_ms: float, status: str = "success", error_type: Optional[str] = None, **attributes: Any) -> Span:
    """A finished span ending now (for work timed elsewhere, such as a search run in a worker thread)."""
    active = _ACTIVE.get()
    if not active:
        return NullSpan()
    trace, parent, _ = active
    end = _now_ms()
    recorded = _open(trace, name, parent, attributes, start_ms=end - max(0.0, duration_ms))
    recorded.end_ms = end
    return recorded.mark(status, error_type)


def _open(trace: Trace, name: str, parent: Optional[str], attributes: Dict[str, Any], start_ms: Optional[float] = None) -> Span:
    if not CODE.match(name):
        trace.rejected += 1
        name = "rag.invalid_span_name"
    created = Span(name=name, span_id=new_id(), parent_id=parent, start_ms=start_ms if start_ms is not None else _now_ms(), trace=trace)
    created.set(**attributes)
    trace.spans.append(created)
    return created


class Tracer:
    def __init__(self, enabled: bool = True, exporters: Sequence[Any] = ()) -> None:
        self.enabled, self.exporters = enabled, list(exporters)

    @contextmanager
    def request(self, trace_id: str, request_id: Optional[str] = None, name: str = "rag.request", **attributes: Any) -> Iterator[Span]:
        """Start a trace (or, when one is already active, a child span of it: the API starts the trace, the service joins it)."""
        if _ACTIVE.get():
            with span(name, **attributes) as joined:
                yield joined
            return
        if not self.enabled:
            yield NullSpan()
            return
        trace = Trace(trace_id=trace_id, request_id=request_id or new_id())
        root = _open(trace, name, None, attributes)
        token = _ACTIVE.set((trace, root.span_id, self))
        try:
            yield root
        except BaseException as error:
            if root.status == "success":
                root.mark(status_for_error(type(error).__name__), type(error).__name__)
            raise
        finally:
            root.end_ms = _now_ms()
            _ACTIVE.reset(token)
            self._export(trace)

    def _export(self, trace: Trace) -> None:
        for exporter in self.exporters:
            try:
                exporter.export(trace)
            except Exception as error:  # noqa: BLE001 - tracing must never break an answer
                logger.error("rag.trace export_failed exporter=%s error=%s", type(exporter).__name__, type(error).__name__)
