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


@router.get("/cache")
def cache_state(_admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Whether each cache is on, its size, TTL, evictions and expirations."""
    stats = service.cache_stats()
    return {"enabled": stats is not None, "caches": stats or {}}


@router.post("/cache/invalidate")
def cache_invalidate(body: InvalidateRequest, admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    """Drop cached entries: everything (default), one cache, or the entries that depend on given documents or versions. Always safe."""
    if service.cache is None:
        return {"enabled": False, "invalidated": {}}
    counts = service.cache.invalidate(body.cache, body.document_ids, body.version_ids)
    audit.info("rag.audit cache_invalidate user=%s cache=%s documents=%d versions=%d removed=%s", admin["username"], body.cache,
               len(body.document_ids), len(body.version_ids), counts)
    return {"enabled": True, "invalidated": counts}


@router.get("/traces")
def recent_traces(limit: int = Query(50, ge=1, le=500), _admin: dict = Depends(require_admin),
                  service: RagService = Depends(get_service)) -> dict:
    """The most recent traces, newest first, each with its slowest stage."""
    return {"traces": service.traces.recent(limit)}


@router.get("/traces/{trace_id}")
def one_trace(trace_id: str, _admin: dict = Depends(require_admin), service: RagService = Depends(get_service)) -> dict:
    trace = service.traces.get(trace_id)
    if trace is None:
        raise HTTPException(404, "trace not found (only recent traces are kept, in memory)")
    return trace


@router.get("/metrics/prometheus", response_class=PlainTextResponse)
def prometheus_metrics(_admin: dict = Depends(require_admin)) -> str:
    """The bounded-label metrics in Prometheus text format."""
    return METRICS.prometheus()
