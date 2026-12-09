"""Evidence shown to the model and the model's parsed reply (A3). Text fields are never logged and are hidden from repr."""
from typing import List, Literal, Optional, Tuple

from pydantic import Field

from app.rag.base import Frozen


class EvidenceItem(Frozen):
    """One source shown to the model. `source_id` (S1, S2, ...) is what the model cites; code maps it back to the chunk."""
    source_id: str
    chunk_id: int
    document_id: int
    document_version_id: int
    version_number: Optional[int] = None
    document_type: Optional[str] = None
    page_start: int
    page_end: int
    section_title: Optional[str] = None
    text: str = Field(repr=False)  # exactly the text the model saw (possibly cut at the token budget)
    tokens: int = 0
    truncated: bool = False
    original_text: str = Field("", repr=False)  # the chunk exactly as stored; every quote must be found here too (A5)
    table: bool = False  # rendered as a table (A5): claim numbers must come from the quoted row
    compressed: bool = False  # irrelevant sentences left out (A5)
    found_by: Tuple[str, ...] = ()  # the search methods that returned this chunk: dense, bm25, metadata_*, kg (kg = the knowledge graph found or confirmed it)


class EvidencePack(Frozen):
    """What goes into the prompt, and how the token budget was spent. Counts only are traced."""
    items: Tuple[EvidenceItem, ...] = ()
    question_language: Literal["tamil", "english", "mixed"] = "english"
    budget_tokens: int = 0  # room for evidence after the fixed prompt and the answer reserve
    evidence_tokens: int = 0
    dropped_for_budget: int = 0


class ModelCitation(Frozen):
    """One citation: a source id and an excerpt that must be found, exactly, in that source."""
    source_id: str
    quote: str = Field(repr=False)


class ModelClaim(Frozen):
    text: str = Field(repr=False)
    citations: Tuple[ModelCitation, ...] = Field(..., min_length=1)

    @property
    def source_ids(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(citation.source_id for citation in self.citations))


class ModelOutput(Frozen):
    """The model's reply, parsed from the JSON schema (see generation/schema.py). Never logged."""
    status: Literal["answered", "insufficient_evidence", "conflicting_evidence"]
    refusal_reason: Literal["none", "not_in_sources", "question_unclear", "advice_not_permitted", "unsafe_request"] = "none"
    claims: Tuple[ModelClaim, ...] = ()
    conflicting_source_ids: Tuple[str, ...] = ()
    confidence: Literal["high", "medium", "low"] = "low"
    follow_up_questions: Tuple[str, ...] = ()  # suggested next questions, written in the same reply; unverified, shown only under a verified answer


class Generation(Frozen):
    output: ModelOutput
    model: str
    prompt_version: str
    prompt_hash: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    queue_ms: float = 0.0  # A6: time spent waiting for the model gate
    load_ms: float = 0.0  # A6: model load time (always 0 for Claude)

