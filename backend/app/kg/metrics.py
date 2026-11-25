"""KG usage metrics: in-process counters, no text of any kind. Exposed by the admin health endpoint (api/kg.py) and read by the evaluation.

Counted: searches, searches that returned chunks, empty results, fallbacks by warning CODE, latency (a ring of the last samples, for p50/p95), chunks returned,
KG-only chunks kept and capped by the fusion stage. Nothing here records a question, an entity name, a quote or a chunk id."""
import threading
from collections import Counter, deque
from typing import Any, Deque, Dict

_lock = threading.Lock()
_counters: Counter = Counter()
_latency_ms: Deque[float] = deque(maxlen=1000)


def record_search(result: Any) -> None:
    with _lock:
        _counters["searches"] += 1
        _counters[f"mode_{result.search_mode}"] += 1
        _counters["with_chunks" if result.chunks else "empty"] += 1
        _counters["chunks_returned"] += len(result.chunks)
        for code in result.warnings:
            _counters[f"warning:{code.split(':')[0]}"] += 1
        _latency_ms.append(result.elapsed_ms)


def record_fusion(kg_only_kept: int, kg_only_capped: int) -> None:
    with _lock:
        _counters["kg_only_kept"] += kg_only_kept
        _counters["kg_only_capped"] += kg_only_capped


def _percentile(values, q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 1)


def snapshot() -> Dict[str, Any]:
    with _lock:
        samples = list(_latency_ms)
        counters = dict(_counters)
    return {"counters": counters, "latency_ms": {"samples": len(samples), "p50": _percentile(samples, 0.5), "p95": _percentile(samples, 0.95),
                                                 "max": round(max(samples), 1) if samples else 0.0}}


def reset() -> None:
    with _lock:
        _counters.clear()
        _latency_ms.clear()
