"""ResultFusionService: what happens to ranked search results before they are shown.

Stages, in this order:
  1  normalise      every result -> one common object keyed by the canonical chunk id (live, visible chunks only)
  2A group          appearances grouped by chunk id, none dropped
  2B exact dedupe   identical normalised text -> one representative, the others recorded
  3  RRF            sum of 1 / (k + rank) over all ranked lists, per-method breakdown
  2C near-dedupe    conservative suppression of near-duplicates, in RRF order (switchable)
  4  access         last check of live/active/authorised
  5  select         top_k by RRF score
No reranking and no new retrieval happen here. The same input always gives the same ranking (the trace id and the
timestamps are the only things that differ between runs).
"""
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from app.db.chunks_repo import live_tag
from app.search.filters import SearchFilters
from app.search.result_fusion.exact_dedupe import exact_content_dedupe, group_by_chunk
from app.search.result_fusion.models import FusionGroup, RawResult
from app.search.result_fusion.near_dedupe import suppress_near_duplicates
from app.search.result_fusion.normalize import normalize
from app.search.result_fusion.repository import FusionRepository
from app.search.result_fusion.rrf import apply_rrf, protect_top_ranked
from app.search.result_fusion.settings import DEFAULT_TOP_K, FusionSettings
from app.search.result_fusion.visibility import enforce_visibility

logger = logging.getLogger("search.fusion")


class FusionInputError(ValueError):
    """The request is too large or otherwise cannot be fused."""


@dataclass(frozen=True)
class QueryVariation:
    query_id: str
    results: Sequence[RawResult]


@dataclass
class FusionOutcome:
    results: List[dict]
    total_unique_chunks: int
    total_input_results: int
    duplicate_groups: List[dict]
    suppressed_duplicates: List[dict]
    trace_id: str
    stats: Dict[str, Any] = field(default_factory=dict)


def result_view(position: int, group: FusionGroup, trace_id: str) -> dict:
    chunk = group.chunk
    return {
        "position": position, "chunk_id": chunk.chunk_id, "document_id": chunk.document_id,
        "document_version_id": chunk.document_version_id, "version_number": chunk.version_number,
        "content": chunk.content, "content_hash": group.appearances[0].content_hash,
        "embedding_model_version": chunk.embedding_model_version,
        "page_start": chunk.page_start, "page_end": chunk.page_end, "section_title": chunk.section_title,
        "metadata": chunk.metadata, "rrf_score": group.rrf_score, "method_scores": group.method_scores,
        "search_methods": sorted({a.search_method for a in group.appearances}),
        "query_ids": sorted({a.query_id for a in group.appearances}),
        "appearances": [{"query_id": a.query_id, "search_method": a.search_method, "rank": a.rank,
                         "raw_score": a.raw_score} for a in group.appearances],
        "duplicate_chunk_ids": group.exact_duplicates, "suppressed_duplicates": group.suppressed, "trace_id": trace_id,
    }


class ResultFusionService:
    def __init__(self, repository: FusionRepository, settings: Optional[FusionSettings] = None) -> None:
        self.repository = repository
        self.settings = settings or FusionSettings.from_env()

    def fuse(self, variations: Sequence[QueryVariation], top_k: int = DEFAULT_TOP_K,
             filters: Optional[SearchFilters] = None, near_duplicates: Optional[bool] = None) -> FusionOutcome:
        started, trace_id = time.monotonic(), uuid.uuid4().hex
        raws = [raw for variation in variations for raw in variation.results]
        if len(raws) > self.settings.max_input_results:
            raise FusionInputError(f"too many input results ({len(raws)}); the limit is {self.settings.max_input_results}")
        k, scope = self.settings.rrf_k, (filters.access if filters else None)

        normalized = normalize(raws, self.repository, filters)  # 1
        groups = group_by_chunk(normalized.results, normalized.chunks)  # 2A
        groups, duplicate_groups = exact_content_dedupe(groups, k, self.settings.exact_dedup_scope)  # 2B
        ranked = apply_rrf(groups, k, self.settings.method_weights or None)
        if self.settings.method_weights and self.settings.protect_top > 0:
            ranked = protect_top_ranked(ranked, k, self.settings.protect_top, self.settings.method_weights)
        ranked = ranked[:self.settings.max_candidates]  # 3

        suppressed: List[dict] = []
        if self.settings.near_dup_enabled and near_duplicates is not False:  # 2C
            vectors = self.repository.load_embeddings([g.chunk_id for g in ranked])
            ranked, suppressed = suppress_near_duplicates(ranked, vectors, self.settings, top_k)
        ranked, blocked = enforce_visibility(ranked, live_tag(), scope)  # 4
        selected = ranked[:top_k]  # 5

        latency_ms = int((time.monotonic() - started) * 1000)
        exact_removed = sum(len(r["duplicate_chunk_ids"]) for r in duplicate_groups)
        stats = {"input_results": len(raws), "invalid_ids": normalized.invalid, "unresolved_vector_ids": normalized.unresolved,
                 "not_available": normalized.not_available, "unique_chunks": normalized.unique_ids,
                 "exact_duplicates_removed": exact_removed, "near_duplicates_suppressed": len(suppressed),
                 "blocked_at_final_check": blocked, "returned": len(selected), "latency_ms": latency_ms}
        logger.info("fusion trace=%s input=%d unique=%d exact_duplicates=%d near_duplicates=%d returned=%d "
                    "not_available=%d invalid=%d latency_ms=%d", trace_id, len(raws), normalized.unique_ids, exact_removed,
                    len(suppressed), len(selected), normalized.not_available, normalized.invalid + normalized.unresolved,
                    latency_ms)
        return FusionOutcome(
            results=[result_view(i, group, trace_id) for i, group in enumerate(selected, start=1)],
            total_unique_chunks=normalized.unique_ids, total_input_results=len(raws), duplicate_groups=duplicate_groups,
            suppressed_duplicates=suppressed, trace_id=trace_id, stats=stats)
