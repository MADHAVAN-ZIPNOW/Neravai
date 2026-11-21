"""A4 query-intelligence models. Values that come from the question (entities, rewrites, sub-questions) are hidden from repr and never
logged; only names, kinds, codes and counts may leave this object."""
from typing import Dict, Literal, Optional, Tuple

from pydantic import Field

from app.rag.base import Frozen
from app.search.filters import SearchFilters

QueryLanguage = Literal["english", "tamil", "mixed", "unknown"]
QuestionType = Literal["factual", "definitional", "comparative", "procedural", "timeline", "entity_lookup", "document_lookup", "unclear"]
EntityKind = Literal["case_number", "date", "year", "court", "section", "statute", "party", "document_type", "language"]


class Entity(Frozen):
    kind: EntityKind
    value: str = Field(repr=False)
    certain: bool = False  # only a certain entity may become a filter


class QueryAnalysis(Frozen):
    """What the system understood about the question. The original question itself stays in RagRequest, unchanged."""
    language: QueryLanguage = "unknown"
    question_type: QuestionType = "unclear"
    entities: Tuple[Entity, ...] = ()
    filters: Optional[SearchFilters] = Field(None, repr=False)  # extracted, for the metadata-filtered searches only
    filters_applied: Tuple[str, ...] = ()  # names only
    filters_skipped: Tuple[str, ...] = ()  # names of candidates not applied (uncertain, or the caller already set that filter)
    answerable_from_documents: bool = True
    requests_legal_advice: bool = False
    ambiguous: bool = False
    needs_decomposition: bool = False
    rewrite: Optional[str] = Field(None, repr=False)  # an extra retrieval query; never replaces the original question
    rewrite_method: Literal["none", "rules", "model"] = "none"
    rewrites_rejected: int = 0
    extra_queries: Tuple[str, ...] = Field((), repr=False)  # multi-query
    sub_questions: Tuple[str, ...] = Field((), repr=False)  # decomposition
    prompt_version: Optional[str] = None  # the query-intelligence prompt, when the model was used
    prompt_hash: Optional[str] = None

    @property
    def required_identifiers(self) -> Tuple[str, ...]:
        """Case numbers, dates and section numbers the user named: evidence that answers the question should mention them."""
        return tuple(e.value for e in self.entities if e.kind in ("case_number", "date", "section"))


class QueryUsage(Frozen):
    """The budget spent so far by one request. The refinement loop checks it before every extra step."""
    started_at: float = 0.0  # time.monotonic() when the request started
    retrieval_calls: int = 0
    llm_tokens: int = 0  # query-intelligence model calls only (the A3 answer has its own window)
    refinement_rounds: int = 0


class SufficiencyResult(Frozen):
    """The code-made evidence decision. Counts, codes and chunk ids only, except the conflicting sentences (exact chunk text, never logged)."""
    decision: Literal["sufficient", "insufficient", "conflicting", "needs_refinement"]
    reason: str
    relevant_chunks: int = 0
    candidates: int = 0
    missing_identifiers: int = 0
    conflicting_chunk_ids: Tuple[int, ...] = ()
    conflict_quotes: Dict[int, str] = Field(default_factory=dict, repr=False)
