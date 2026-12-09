"""Admin-only operations for the RAG answer path (A6): cache state and invalidation, recent traces, Prometheus metrics.

Like the answer route, these answer 404 while RAG_ENDPOINT_ENABLED is off. Everything returned is ids, counts, codes and timings: traces
and metrics are built from allow-listed attributes and bounded labels, and the cache view shows sizes, never keys or entries.
"""
import logging
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import require_admin
from app.api import rag_answers
from app.api.rag_answers import endpoint_enabled, get_service
from app.rag.metrics import METRICS
from app.rag.service import RagService

audit = logging.getLogger("rag.audit")
router = APIRouter(prefix="/api/v1/rag", tags=["rag"], dependencies=[Depends(endpoint_enabled)])


class InvalidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cache: Literal["all", "query", "answer"] = "all"
    document_ids: List[int] = Field(default_factory=list, max_length=1000)
    version_ids: List[int] = Field(default_factory=list, max_length=1000)


def cache_services(default: RagService) -> List[RagService]:
    """The default service and every per-model service built so far. Each answers with its own model and, on the memory backend, holds its own caches, so the
    admin view and invalidation must cover all of them (the web app always names a model, so the default service alone would show nothing)."""
    with rag_answers._services_lock:
        others = list(rag_answers._services.values())
    return [s for s in [default, *others] if s.cache is not None]


def merged_stats(services: List[RagService]) -> dict:
    """Per cache: the sizes and counters summed over the services (memory), or taken once (Redis: every service reads the one shared store)."""
    merged: dict = {}
    for service in services:
        for name, stats in (service.cache_stats() or {}).items():
            if name not in merged:
                merged[name] = dict(stats)
            elif stats.get("backend") != "redis":
                for key in ("entries", "evictions", "expirations"):
                    merged[name][key] = merged[name].get(key, 0) + stats.get(key, 0)
    return merged


@router.get("/cache",
        summary="Show RAG cache state",
        description="Shows whether each cache is on, with its size, TTL, evictions and expirations. Admin only: 403 for other roles, 401 if not signed in, and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}})
def cache_state(_admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Whether each cache is on, its backend, size, TTL, evictions and expirations, over every model's service."""
    services = cache_services(service)
    stats = merged_stats(services)
    return {"enabled": bool(services), "caches": stats, "services": len(services)}


@router.post("/cache/invalidate",
        summary="Invalidate RAG cache entries",
        description="Drops cached entries: everything (default), one cache (query or answer), or the entries that depend on the given document or version ids. Always safe, and the action is audit-logged. Admin only: 403 for other roles, 401 if not signed in, 404 while the RAG endpoint is switched off, and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}, "422": {"description": "Invalid request body"}})
def cache_invalidate(body: InvalidateRequest, admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Drop cached entries: everything (default), one cache, or the entries that depend on given documents or versions. Always safe. Reaches every model's service;
    a shared Redis store is invalidated once. A cache that fails (Redis down) is reported by error class, the others still run."""
    services = cache_services(service)
    if not services:
        return {"enabled": False, "invalidated": {}}
    counts: dict = {}
    errors: List[str] = []
    shared_done = False
    for each in services:
        if each.cache.backend == "redis":
            if shared_done:
                continue
            shared_done = True
        try:
            for name, removed in each.cache.invalidate(body.cache, body.document_ids, body.version_ids).items():
                counts[name] = counts.get(name, 0) + removed
        except Exception as error:  # noqa: BLE001 - reported by class name only
            errors.append(type(error).__name__)
    audit.info("rag.audit cache_invalidate user=%s cache=%s documents=%d versions=%d removed=%s errors=%s", admin["username"], body.cache,
               len(body.document_ids), len(body.version_ids), counts, errors)
    return {"enabled": True, "invalidated": counts, **({"errors": errors} if errors else {})}


@router.get("/traces",
        summary="List recent RAG traces",
        description="Returns the most recent traces, newest first, each with its slowest stage. The limit query parameter is 1 to 500 (default 50). Admin only: 403 for other roles, 401 if not signed in, 404 while the RAG endpoint is switched off, 422 for a limit out of range.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}, "422": {"description": "limit out of range"}})
def recent_traces(limit: int = Query(50, ge=1, le=500), _admin: dict = Depends(require_admin),
                  service: RagService = Depends(get_service)) -> dict:
    """The most recent traces, newest first, each with its slowest stage."""
    return {"traces": service.traces.recent(limit)}


@router.get("/traces/{trace_id}",
        summary="Get one RAG trace",
        description="Returns a single recent trace by its trace id. Admin only: 403 for other roles and 401 if not signed in. Answers 404 if the trace is unknown, since only recent traces are kept in memory, or the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "Trace not found, or RAG endpoint is switched off"}})
def one_trace(trace_id: str, _admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    trace = service.traces.get(trace_id)
    if trace is None:
        raise HTTPException(404, "trace not found (only recent traces are kept, in memory)")
    return trace


@router.get("/metrics/prometheus", response_class=PlainTextResponse,
        summary="Get Prometheus metrics text",
        description="Returns the bounded-label metrics in Prometheus text format. Admin only: 403 for other roles, 401 if not signed in, and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}})
def prometheus_metrics(_admin: dict = Depends(require_admin)) -> str:
    """The bounded-label metrics in Prometheus text format."""
    return METRICS.prometheus()
