"""Stage 1: every search result becomes one common object, keyed by the canonical chunk id (document_chunks.id).

Identity comes only from ids, never from text. A retriever that returns a multi-vector row id instead of a chunk id is
mapped to the canonical chunk id; one that cannot be mapped is counted and left out, not guessed.
"""
import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from app.search.filters import SearchFilters
from app.search.result_fusion.models import ChunkRecord, NormalizedResult, RawResult
from app.search.result_fusion.repository import FusionRepository


@dataclass
class Normalized:
    results: List[NormalizedResult]
    chunks: Dict[int, ChunkRecord]
    invalid: int = 0  # no usable id at all
    unresolved: int = 0  # a vector id that does not map to exactly one chunk
    not_available: int = 0  # a real chunk id that is not live, not active, not allowed or outside the filters
    unique_ids: int = field(default=0)


def canonical_id(value: Any) -> Optional[int]:
    """A positive whole number given as an int or as text such as '42' or ' 042 '; anything else is None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip()) or None
    return None


def stored_or_computed_hash(chunk: ChunkRecord) -> Optional[str]:
    """The ingestion hash when the chunk has one, else a SHA-256 of its content (None for empty content)."""
    if chunk.content_hash:
        return chunk.content_hash
    return hashlib.sha256(chunk.content.encode("utf-8")).hexdigest() if chunk.content else None


def to_normalized(raw: RawResult, chunk: ChunkRecord) -> NormalizedResult:
    return NormalizedResult(
        chunk_id=chunk.chunk_id, document_id=chunk.document_id, document_version_id=chunk.document_version_id,
        content=chunk.content, content_hash=stored_or_computed_hash(chunk),
        embedding_model_version=chunk.embedding_model_version, page_start=chunk.page_start, page_end=chunk.page_end,
        metadata=chunk.metadata, search_method=raw.search_method, query_id=raw.query_id, raw_score=raw.raw_score,
        rank=raw.rank, retrieved_at=raw.retrieved_at)


def normalize(raws: Sequence[RawResult], repository: FusionRepository, filters: Optional[SearchFilters]) -> Normalized:
    """Map ids to canonical chunk ids, load the live visible chunks once, and build one NormalizedResult per appearance."""
    outcome = Normalized(results=[], chunks={})
    needs_mapping = [canonical_id(r.vector_id) for r in raws if canonical_id(r.chunk_id) is None]
    mapped = repository.resolve_vector_ids([v for v in needs_mapping if v is not None])
    resolved = []
    for raw in raws:
        chunk_id = canonical_id(raw.chunk_id)
        if chunk_id is None:
            vector_id = canonical_id(raw.vector_id)
            if vector_id is None:
                outcome.invalid += 1
                continue
            chunk_id = mapped.get(vector_id)
            if chunk_id is None:
                outcome.unresolved += 1
                continue
        resolved.append((raw, chunk_id))
    outcome.chunks = repository.load_chunks({chunk_id for _raw, chunk_id in resolved}, filters)
    for raw, chunk_id in resolved:
        chunk = outcome.chunks.get(chunk_id)
        if chunk is None:
            outcome.not_available += 1
            continue
        outcome.results.append(to_normalized(raw, chunk))
    outcome.unique_ids = len({r.chunk_id for r in outcome.results})
    return outcome
