"""Typed models for the RAG pipeline (Pydantic v2, frozen). One RagContext flows through the stages; each stage returns an updated copy.

Nothing in a trace or a log may hold question, answer or chunk text: only ids, counts, hashes, codes and error type names.
`Candidate.content` carries chunk text because later stages need it; it is never copied into a trace event.
"""
from datetime import date
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import Field, field_validator

from app.rag.answer_models import EvidenceItem, EvidencePack, Generation, ModelCitation, ModelClaim, ModelOutput  # noqa: F401  (re-exported)
from app.rag.base import Frozen, new_trace_id  # noqa: F401  (re-exported)
from app.rag.query.models import QueryAnalysis, QueryUsage, SufficiencyResult
from app.rag.response_models import (Citation, EvidenceVerdict, GroundingInfo, ModelInfo, RagAnswer, Refusal,  # noqa: F401  (re-exported)
                                     RetrievalInfo)
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from app.search.schemas import FiltersIn

MAX_QUESTION_CHARS = 2000

# ---- request ----

class HistoryTurn(Frozen):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class RagOptions(Frozen):
    as_of: Optional[date] = Field(None, description="only versions indexed on or before this date (historical versions are not stored)")
    model: Optional[Literal["opus", "sonnet", "haiku"]] = Field(None, description="which Claude model answers (only when Claude is the provider)")
    chat_id: Optional[int] = Field(None, ge=1, description="limit the answer to the documents uploaded in this chat (the caller's own chat only)")


class RagRequest(Frozen):
    """POST /api/v1/rag/answers body. `conversation_id` is accepted and echoed in the audit log; conversation storage is not part of Phase A."""
    question: str = Field(..., max_length=MAX_QUESTION_CHARS)
    conversation_id: Optional[str] = Field(None, max_length=64)
    history: List[HistoryTurn] = Field(default_factory=list, max_length=50)
    filters: FiltersIn = Field(default_factory=FiltersIn)
    options: RagOptions = Field(default_factory=RagOptions)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be empty")
        return value.strip()


class UserScope(Frozen):
    """Who is asking and what they may see (the existing allow-list policy; applied in SQL by every search)."""
    username: str
    role: str
    access: AccessScope = UNRESTRICTED


# ---- tables ----

class TableRow(Frozen):
    row_index: int
    row_id: Optional[str] = None  # first cell when it looks like an identifier, else null (never guessed)
    cells: Tuple[str, ...]
    ragged: bool = False  # cell count differs from the headers: cells are positional, not tied to a header


class TableInfo(Frozen):
    """Structure recovered from a table chunk's text at read time (nothing is stored; see docs/rag-phase-a-plan.md section 10)."""
    table_key: str
    document_type: Optional[str] = None
    page_start: int
    page_end: int
    headers: Tuple[str, ...] = ()
    header_confidence: Literal["high", "low"] = "low"  # low: no trustworthy header row, so no column-specific answers
    column_count: int = 0
    rows: Tuple[TableRow, ...] = ()


# ---- candidates ----

class Candidate(Frozen):
    chunk_id: int
    document_id: int
    document_version_id: int
    version_number: Optional[int] = None
    document_type: Optional[str] = None
    court: Optional[str] = None
    page_start: int
    page_end: int
    section_title: Optional[str] = None
    content: str = Field(repr=False)
    metadata: Dict[str, Any] = Field(default_factory=dict, repr=False)
    score: float = 0.0  # the fused RRF score
    adjusted_score: float = 0.0  # after type weighting and authority; what the diversity step orders by
    methods: Tuple[str, ...] = ()
    query_ids: Tuple[str, ...] = ()
    authority: Optional[Dict[str, float]] = None  # component breakdown, for explanation
    dense_score: Optional[float] = None  # best cosine similarity of the dense searches that found it (A4 sufficiency); None if none did
    table: Optional[TableInfo] = None

    @property
    def is_table(self) -> bool:
        return bool(self.metadata.get("has_table")) or self.table is not None

    @classmethod
    def from_fusion(cls, result: Dict[str, Any]) -> "Candidate":
        """Build a candidate from one result of ResultFusionService (its response view)."""
        metadata = result.get("metadata") or {}
        score = float(result["rrf_score"])
        dense = [a.get("raw_score") for a in result.get("appearances", ()) if a.get("search_method") in ("dense", "metadata_dense")]
        dense = [float(d) for d in dense if d is not None]
        return cls(
            chunk_id=result["chunk_id"], document_id=result["document_id"], document_version_id=result["document_version_id"],
            version_number=result.get("version_number"), document_type=metadata.get("document_type"), court=metadata.get("court"),
            page_start=result["page_start"], page_end=result["page_end"], section_title=result.get("section_title"),
            content=result["content"], metadata=metadata, score=score, adjusted_score=score,
            methods=tuple(result.get("search_methods", ())), query_ids=tuple(result.get("query_ids", ())), dense_score=max(dense) if dense else None)


class DroppedCandidate(Frozen):
    chunk_id: int
    document_id: int
    reason: Literal["document_cap", "type_cap", "evidence_limit", "near_duplicate", "section_cap"]


# ---- retrieval ----

class PlannedQuery(Frozen):
    query_id: str = Field(..., min_length=1, max_length=32)
    text: str = Field(..., min_length=1, repr=False)


class RetrievalPlan(Frozen):
    """What to search and with which filters. Every search carries `hard_filters`: the user's explicit filters and the access scope
    (never optional, see validate_plan). Only the metadata-filtered methods also use `metadata_filters`, the planner's extracted,
    uncertain filters on top of the hard ones, so a user's filter can never be bypassed by an unfiltered search."""
    queries: Tuple[PlannedQuery, ...] = Field(..., min_length=1)
    methods: Tuple[str, ...] = Field(..., min_length=1)
    top_k: int = Field(..., ge=1, le=100)
    hard_filters: SearchFilters
    metadata_filters: Optional[SearchFilters] = None

    def filters_for(self, method: str) -> SearchFilters:
        if method.startswith("metadata_"):
            if self.metadata_filters is None:
                raise ValueError(f"{method} needs metadata filters and the plan has none")
            return self.metadata_filters
        return self.hard_filters


class SearchRun(Frozen):
    """One attempted search. Only codes and numbers: never text."""
    method: str
    status: Literal["ok", "timeout", "error", "circuit_open", "skipped"]
    latency_ms: float = 0.0
    hit_count: int = 0
    attempts: int = 1
    error_type: Optional[str] = None
    breaker_state: Optional[Literal["closed", "open", "half_open"]] = None
    fallback_for: Optional[str] = None  # set when this search stood in for a failed one
    dependency: Optional[str] = None  # a shared dependency that failed, for example "embedding"


class RetrievalResult(Frozen):
    """What retrieval produced: ranked hits per query and method, one SearchRun per attempted search, and the degraded flags."""
    lists: Dict[str, Dict[str, Tuple[Dict[str, Any], ...]]] = Field(default_factory=dict, repr=False)  # query_id -> method -> hits
    runs: Tuple[SearchRun, ...] = ()
    degraded: bool = False
    failed_components: Tuple[str, ...] = ()
    unavailable: bool = False  # no search produced a result at all
    elapsed_ms: float = 0.0


# ---- trace ----

class TraceEvent(Frozen):
    stage: str
    status: Literal["ok", "skipped", "degraded", "failed", "not_run"]
    latency_ms: float = 0.0
    detail: Optional[str] = None  # a code, e.g. "disabled" or an error type name
    counts: Dict[str, int] = Field(default_factory=dict)


# ---- the context that flows through the stages ----

class RagContext(Frozen):
    request: RagRequest
    scope: UserScope
    trace_id: str = Field(default_factory=new_trace_id)
    analysis: Optional[QueryAnalysis] = None  # A4 query understanding; the original question stays in `request`, unchanged
    usage: QueryUsage = Field(default_factory=QueryUsage)  # A4 budget spent so far (searches, model tokens, refinement rounds)
    plan: Optional[RetrievalPlan] = None
    retrieval: Optional[RetrievalResult] = None
    candidates: Tuple[Candidate, ...] = ()
    dropped: Tuple[DroppedCandidate, ...] = ()
    searches: Tuple[SearchRun, ...] = ()
    evidence: Optional[EvidencePack] = None
    generation: Optional[Generation] = None
    sufficiency: Optional[SufficiencyResult] = None  # A4 code-made evidence decision (counts and chunk ids, no text)
    verdict: Optional[EvidenceVerdict] = None
    answer: Optional[RagAnswer] = None  # set by the verify stage, or by any stage that refuses
    degraded: bool = False
    degraded_reasons: Tuple[str, ...] = ()
    stop_reason: Optional[str] = None  # a stage sets this to end the pipeline cleanly (for example "unavailable")
    cacheable: bool = True  # A6: false for runs whose results must not be cached (a decomposition sub-question)
    trace: Tuple[TraceEvent, ...] = ()

    def but(self, **changes: Any) -> "RagContext":
        """A copy with the given fields replaced (the context itself is never modified)."""
        return self.model_copy(update=changes)

    def degrade(self, reason: str) -> "RagContext":
        return self.but(degraded=True, degraded_reasons=self.degraded_reasons + (reason,))
