"""Where finished traces go: a JSON log line (`rag.trace` logger) and an in-memory ring buffer for the admin trace view.

Both receive the exported form only: span names, timings, statuses, error codes and allow-listed attributes. Nothing is written to disk by
this module; the log line follows the normal logging configuration.
"""
import json
import logging
import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional

from app.rag.observability.tracing import Trace

logger = logging.getLogger("rag.trace")


class LogExporter:
    def export(self, trace: Trace) -> None:
        logger.info("rag.trace %s", json.dumps(trace.export(), separators=(",", ":"), sort_keys=True))


class RingBufferExporter:
    """The most recent traces, newest last. Bounded: the oldest is dropped when full."""

    def __init__(self, size: int) -> None:
        self.size = size
        self._traces: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._lock = threading.Lock()

    def export(self, trace: Trace) -> None:
        if self.size <= 0:
            return
        exported = trace.export()
        with self._lock:
            self._traces[trace.trace_id] = exported
            self._traces.move_to_end(trace.trace_id)
            while len(self._traces) > self.size:
                self._traces.popitem(last=False)

    def get(self, trace_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._traces.get(trace_id)

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Newest first; a summary per trace (the slowest stage included) for finding slow requests quickly."""
        with self._lock:
            traces = list(self._traces.values())[-limit:][::-1]
        return [summary(t) for t in traces]

    def clear(self) -> None:
        with self._lock:
            self._traces.clear()


def summary(exported: Dict[str, Any]) -> Dict[str, Any]:
    stages = [s for s in exported["spans"] if s["name"].startswith("rag.stage.")]
    slowest = max(stages, key=lambda s: s["duration_ms"], default=None)
    answer = next((s["attributes"] for s in exported["spans"] if s["name"] == "rag.answer"), {})
    root = {**answer, **(exported["spans"][0]["attributes"] if exported["spans"] else {})}  # the API root, or the answer span itself
    return {"trace_id": exported["trace_id"], "request_id": exported["request_id"], "status": exported["status"],
            "duration_ms": exported["duration_ms"], "answer_status": root.get("rag.answer.status"), "cache": root.get("rag.cache.outcome"),
            "slowest_stage": slowest["name"] if slowest else None, "slowest_stage_ms": slowest["duration_ms"] if slowest else None,
            "spans": len(exported["spans"]), "rejected_attributes": exported["rejected_attributes"]}
