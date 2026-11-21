"""The objects that move through fusion."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class RawResult:
    """One entry of a retriever's ranked list, as received (already structurally validated)."""
    query_id: str
    search_method: str
    rank: int
    raw_score: Optional[float]
    retrieved_at: datetime
    chunk_id: Any = None  # the canonical id (document_chunks.id), as received (int or numeric text) ...
    vector_id: Any = None  # ... or a multi-vector row id, mapped to the canonical id


@dataclass(frozen=True)
class ChunkRecord:
    """A live chunk as stored. `content_hash` is the ingestion hash and may be missing; it is never trusted for identity."""
    chunk_id: int
    document_id: int
    document_version_id: int
    content: str
    content_hash: Optional[str]
    embedding_model_version: str
    page_start: int
    page_end: int
    section_title: Optional[str]
    metadata: Dict[str, Any]
    version_number: int
    version_status: str
    version_created_at: datetime


@dataclass(frozen=True)
class NormalizedResult:
    """The common shape every search result is converted to (one per appearance in a ranked list)."""
    chunk_id: int
    document_id: int
    document_version_id: int
    content: str
    content_hash: Optional[str]  # the stored hash, or a hash of the content when none is stored; None only for empty content
    embedding_model_version: str
    page_start: int
    page_end: int
    metadata: Dict[str, Any]
    search_method: str
    query_id: str
    raw_score: Optional[float]
    rank: int
    retrieved_at: datetime


@dataclass
class FusionGroup:
    """All appearances of one canonical chunk, plus what fusion learns about it."""
    chunk: ChunkRecord
    appearances: List[NormalizedResult]
    normalized_hash: Optional[str] = None
    rrf_score: float = 0.0
    method_scores: Dict[str, float] = field(default_factory=dict)
    exact_duplicates: List[int] = field(default_factory=list)
    suppressed: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def chunk_id(self) -> int:
        return self.chunk.chunk_id

    @property
    def best_rank(self) -> int:
        return min(a.rank for a in self.appearances)
