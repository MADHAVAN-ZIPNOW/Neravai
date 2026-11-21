"""In-process RAG metrics. Nothing here can hold question, answer or chunk text: only counts, codes and milliseconds (the unit tests prove it).

Two views of the same requests:
- the A3 summary (`requests`, `by_status`, `by_refusal`, ... with p50/p95 latencies), kept unchanged for the existing admin endpoint;
- the A6 registry (`observability/definitions.py`): counters, histograms and gauges with bounded labels, as JSON (`snapshot()["metrics"]`)
  and Prometheus text (`prometheus()`).
Process-local and reset on restart. RAG_METRICS_ENABLED=false stops recording (the endpoint then reports `enabled: false`).
"""
import threading
from collections import Counter
from typing import Dict, Iterable, List, Optional

from app.rag.models import RagAnswer, RagContext
from app.rag.observability.definitions import DEFAULT_STAGES, define_all
from app.rag.observability.recorder import record_request
from app.rag.observability.registry import Registry

LATENCY_WINDOW = 500  # the most recent answers used for the percentiles


def _percentile(values: List[float], share: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round((len(ordered) - 1) * share)))]


class RagMetrics:
    def __init__(self, enabled: bool = True) -> None:
        self._lock = threading.Lock()
        self.enabled = enabled
        self.model, self.prompt_version = "unconfigured", "unconfigured"
        self.registry = Registry(enabled)
        define_all(self.registry, (self.model,), (self.prompt_version,), DEFAULT_STAGES)
        self.reset()

    def configure(self, enabled: bool, model: str, prompt_version: str, stages: Iterable[str] = DEFAULT_STAGES) -> None:
        """Called by the service with its settings: the configured model and prompt version are the only allowed label values."""
        with self._lock:
            self.enabled = self.registry.enabled = enabled
            self.model, self.prompt_version = model, prompt_version
            for family in self.registry.families.values():
                for label, values in (("model", (model,)), ("prompt_version", (prompt_version,)), ("stage", tuple(stages))):
                    if label in family.allowed:
                        family.allow(label, values)

    def reset(self) -> None:
        with self._lock:
            self.requests = 0
            self.by_status: Counter = Counter()
            self.by_refusal: Counter = Counter()
            self.by_confidence: Counter = Counter()
            self.by_cache: Counter = Counter()
            self.degraded = 0
            self.stage_ms: Dict[str, List[float]] = {}
            self.total_ms: List[float] = []
            self.tokens = Counter()
            self.claims = Counter()
        self.registry.reset()

    def record(self, ctx: RagContext, answer: RagAnswer, total_ms: float, cache: str = "off", sub_questions: int = 0) -> None:
        if not self.enabled:
            return
        record_request(self.registry, ctx, answer, total_ms, cache, self.model, self.prompt_version, sub_questions)
        with self._lock:
            self.requests += 1
            self.by_status[answer.status] += 1
            self.by_cache[cache] += 1
            if answer.refusal and ctx.stop_reason:
                self.by_refusal[ctx.stop_reason] += 1
            if answer.confidence:
                self.by_confidence[answer.confidence] += 1
            self.degraded += int(answer.retrieval.degraded)
            self.total_ms = (self.total_ms + [total_ms])[-LATENCY_WINDOW:]
            if cache == "hit":
                return
            for event in ctx.trace:
                if event.status in ("ok", "degraded", "failed"):
                    self.stage_ms[event.stage] = (self.stage_ms.get(event.stage, []) + [event.latency_ms])[-LATENCY_WINDOW:]
            if answer.model:
                self.tokens["prompt"] += answer.model.prompt_tokens
                self.tokens["output"] += answer.model.output_tokens
            if answer.grounding:
                self.claims["proposed"] += answer.grounding.claims_proposed
                self.claims["kept"] += answer.grounding.claims_kept
                self.claims["citations_removed"] += answer.grounding.citations_removed
            if ctx.evidence:
                self.tokens["evidence"] += ctx.evidence.evidence_tokens
                self.tokens["dropped_for_budget_chunks"] += ctx.evidence.dropped_for_budget

    # ---- cache events (counts and codes only) ----
    def cache_lookup(self, cache: str, outcome: str) -> None:
        self.registry.inc("rag_cache_lookups_total", cache=cache, outcome=outcome)

    def cache_write(self, cache: str, outcome: str) -> None:
        self.registry.inc("rag_cache_writes_total", cache=cache, outcome=outcome)

    def cache_revalidation_failed(self, cache: str, reason: str) -> None:
        self.registry.inc("rag_cache_revalidation_failures_total", cache=cache, reason=reason)

    def cache_invalidated(self, cache: str, trigger: str, count: int) -> None:
        self.registry.inc("rag_cache_invalidations_total", count, cache=cache, trigger=trigger)

    def cache_entries(self, cache: str, count: int) -> None:
        self.registry.set("rag_cache_entries", count, cache=cache)

    def snapshot(self, cache: Optional[dict] = None) -> dict:
        with self._lock:
            summary = {
                "enabled": self.enabled,
                "requests": self.requests, "by_status": dict(self.by_status), "by_refusal": dict(self.by_refusal),
                "by_confidence": dict(self.by_confidence), "by_cache": dict(self.by_cache), "degraded": self.degraded,
                "tokens": dict(self.tokens), "claims": dict(self.claims),
                "latency_ms": {"total": {"p50": _percentile(self.total_ms, 0.5), "p95": _percentile(self.total_ms, 0.95)},
                               "stages": {name: {"p50": _percentile(v, 0.5), "p95": _percentile(v, 0.95)} for name, v in self.stage_ms.items()}},
            }
        summary["metrics"] = self.registry.snapshot()
        if cache is not None:
            summary["cache"] = cache
        return summary

    def prometheus(self) -> str:
        return self.registry.prometheus()


METRICS = RagMetrics()
