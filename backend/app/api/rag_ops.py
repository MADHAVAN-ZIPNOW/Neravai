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


@router.get("/cache",
        summary="Show RAG cache state",
        description="Shows whether each cache is on, with its size, TTL, evictions and expirations. Admin only: 403 for other roles, 401 if not signed in, and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}})
def cache_state(_admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Whether each cache is on, its size, TTL, evictions and expirations."""
    stats = service.cache_stats()
    return {"enabled": stats is not None, "caches": stats or {}}


@router.post("/cache/invalidate",
        summary="Invalidate RAG cache entries",
        description="Drops cached entries: everything (default), one cache (query or answer), or the entries that depend on the given document or version ids. Always safe, and the action is audit-logged. Admin only: 403 for other roles, 401 if not signed in, 404 while the RAG endpoint is switched off, and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}, "422": {"description": "Invalid request body"}})
def cache_invalidate(body: InvalidateRequest, admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Drop cached entries: everything (default), one cache, or the entries that depend on given documents or versions. Always safe."""
    if service.cache is None:
        return {"enabled": False, "invalidated": {}}
    counts = service.cache.invalidate(body.cache, body.document_ids, body.version_ids)
    audit.info("rag.audit cache_invalidate user=%s cache=%s documents=%d versions=%d removed=%s", admin["username"], body.cache,
               len(body.document_ids), len(body.version_ids), counts)
    return {"enabled": True, "invalidated": counts}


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
