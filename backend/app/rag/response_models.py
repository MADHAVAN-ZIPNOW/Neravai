"""The response contract of POST /api/v1/rag/answers, and the evidence verdict it carries."""
from typing import List, Literal, Optional, Tuple

from pydantic import Field

from app.rag.base import Frozen


class EvidenceVerdict(Frozen):
    verdict: Literal["sufficient", "insufficient", "conflicting", "needs_clarification", "needs_refinement"]
    reasons: Tuple[str, ...] = ()
    uncovered_terms: Tuple[str, ...] = ()
    thresholds_untuned: bool = True  # true until 15 approved golden questions have been used to tune them



class Citation(Frozen):
    marker: int = 0  # the [n] in the answer text that points here
    chunk_id: int
    document_id: int
    version: Optional[int] = None
    page_start: int
    page_end: int
    section: Optional[str] = None
    quotes: List[str] = Field(default_factory=list)  # the verified excerpts that support the claims citing this source
    source_url: Optional[str] = None  # null until Phase D: the existing viewer route has no access check
    found_by: List[str] = Field(default_factory=list)  # how it was found: dense / bm25 (document search, RAG) and/or kg (the knowledge graph); the UI draws a yellow line for kg


class RetrievalInfo(Frozen):
    methods_used: List[str] = Field(default_factory=list)
    degraded: bool = False
    failed_components: List[str] = Field(default_factory=list)
    as_of_applied: bool = False


class Refusal(Frozen):
    reason: str
    next_steps: List[str] = Field(default_factory=list)


class GroundingInfo(Frozen):
    """What the code-side checks did to the model's claims. Counts only."""
    claims_proposed: int = 0
    claims_kept: int = 0
    claims_dropped: int = 0
    citations_removed: int = 0


class ModelInfo(Frozen):
    model: str
    prompt_version: str
    prompt_tokens: int = 0
    output_tokens: int = 0


class RagAnswer(Frozen):
    """`answer` is built by code from the claims that passed citation and grounding checks, each followed by its [n] markers; it is null for
    every refusal. `status` is "answered" or "conflicting" only when at least one valid citation supports the answer."""
    answer: Optional[str] = None
    opinion: bool = False  # the text includes Claude's own view (an advice question, RAG_ALLOW_LEGAL_ADVICE on): shown labelled as an opinion
    status: Literal["evidence_ready", "answered", "insufficient", "conflicting", "needs_clarification", "unavailable", "no_matching_version"]
    confidence: Optional[Literal["high", "medium", "low", "insufficient"]] = None
    partial: bool = False  # the model said the sources cover only part of the question
    citations: List[Citation] = Field(default_factory=list)
    retrieval: RetrievalInfo = Field(default_factory=RetrievalInfo)
    verdict: Optional[EvidenceVerdict] = None
    refusal: Optional[Refusal] = None
    grounding: Optional[GroundingInfo] = None
    model: Optional[ModelInfo] = None
    trace_id: str
    follow_up_questions: List[str] = Field(default_factory=list)  # 0-4 suggested next questions (written by the answering call, not checked against the sources)
    from_cache: bool = False  # True only on an answer returned from the answer cache (the screen marks it); a fresh answer is always False


