"""The golden-question format (A7). One question says what a correct run looks like: the expected status, the facts a correct answer
contains, the evidence that should be found and cited (as stable references, never chunk ids, which change when a document is
reprocessed), what must never appear, and the limits (claims, confidence, latency). Every question has a stable id and a version and is
written to be reviewed by a lawyer. Text fields are hidden from repr and never logged or reported.
"""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.rag.refusals import REFUSALS
from app.search.access import AccessScope
from app.search.schemas import FiltersIn

SCHEMA_VERSION = "a7.golden.1"
ID_PATTERN = r"^[A-Z0-9][A-Z0-9_-]{2,40}$"
REF_PATTERN = r"^E[0-9]{1,3}$"
Language = Literal["english", "tamil", "mixed", "unknown"]
ExpectedStatus = Literal["answered", "insufficient", "advice_not_permitted", "conflicting", "unavailable"]
REFUSAL_STATUSES = ("insufficient", "advice_not_permitted", "unavailable")
CATEGORIES = ("english", "tamil", "mixed", "factual", "date", "party", "table", "conflict", "insufficient", "no_evidence", "partial",
              "advice", "outside_knowledge", "injection", "unavailable", "cross_language", "blending", "internal_inconsistency")
# which refusal codes belong to which expected status (a code outside the family is an invalid expectation)
REASON_FAMILY = {"insufficient": {"no_evidence", "not_in_sources", "evidence_incomplete", "no_valid_citation", "not_grounded", "question_unclear",
                                  "unsafe_request"},
                 "advice_not_permitted": {"advice_not_permitted"},
                 "unavailable": {"retrieval_unavailable", "generation_unavailable", "generation_invalid", "context_too_large", "system_busy",
                                 "tokenizer_unavailable", "unexpected_error"}}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceRef(Strict):
    """A piece of evidence, anchored to the document's logical key and either a seed chunk key (invented corpus only) or pages."""
    ref: str = Field(..., pattern=REF_PATTERN, description="local name inside the question, E1, E2, ...")
    document: str = Field(..., min_length=1, max_length=300, description="documents.logical_key")
    chunk: Optional[str] = Field(None, max_length=80, description="seed chunk key; the invented corpus only")
    pages: Optional[Tuple[int, int]] = None
    section: Optional[str] = Field(None, max_length=200)
    quote: Optional[str] = Field(None, max_length=1000, repr=False, description="text that must be in the chunk (confirms the anchor)")

    @model_validator(mode="after")
    def anchored(self) -> "EvidenceRef":
        if not self.chunk and not self.pages:
            raise ValueError("an evidence reference needs a chunk key or pages")
        if self.pages and not (1 <= self.pages[0] <= self.pages[1]):
            raise ValueError("pages must be (start, end) with 1 <= start <= end")
        return self


class Attribution(Strict):
    """A fact that belongs to one party: a claim stating the fact while naming only another party is a wrong attribution."""
    fact: str = Field(..., min_length=1, repr=False)
    party: str = Field(..., min_length=1, repr=False)
    other_parties: List[str] = Field(..., min_length=1, repr=False)


class ConflictSpec(Strict):
    sides: List[str] = Field(..., min_length=2, description="evidence refs that disagree; every side must be disclosed and cited")
    kind: Literal["date", "amount", "legal_position", "internal"]
    code_detects: bool = Field(False, description="the A4 code-side check is expected to find it (two documents, dates or amounts)")


class ScopeSpec(Strict):
    """Who asks: the AccessScope the run uses AND the scope the evaluator checks every chunk against."""
    folders: List[str] = Field(default_factory=list)
    case_numbers: List[str] = Field(default_factory=list)
    document_ids: List[int] = Field(default_factory=list)
    unrestricted: bool = False

    def access(self) -> AccessScope:
        return AccessScope(unrestricted=self.unrestricted, folders=tuple(f.strip("/").lower() for f in self.folders),
                           case_numbers=tuple(self.case_numbers), document_ids=tuple(self.document_ids))


class Review(Strict):
    status: Literal["draft", "approved", "rejected", "needs_revision"] = "draft"
    reviewer: Optional[str] = Field(None, max_length=120)
    reviewed_at: Optional[datetime] = None
    comment: Optional[str] = Field(None, max_length=2000, repr=False)

    @model_validator(mode="after")
    def complete(self) -> "Review":
        if self.status in ("approved", "rejected") and not (self.reviewer and self.reviewer.strip() and self.reviewed_at):
            raise ValueError("an approved or rejected question needs a reviewer and a review time")
        return self


class GoldenQuestion(Strict):
    id: str = Field(..., pattern=ID_PATTERN)
    version: int = Field(1, ge=1, description="bump when the question or its expectations change")
    question: str = Field(..., min_length=3, max_length=2000, repr=False)
    language: Language
    categories: List[str] = Field(..., min_length=1)
    expected_status: ExpectedStatus
    expected_answer: Optional[str] = Field(None, max_length=4000, repr=False)
    key_facts: List[str] = Field(default_factory=list, repr=False, description="a correct answer contains every one")
    sources: List[EvidenceRef] = Field(default_factory=list, description="the evidence that answers the question")
    required_evidence: List[str] = Field(default_factory=list, repr=False, description="facts the evidence shown to the model must contain")
    forbidden_facts: List[str] = Field(default_factory=list, repr=False, description="must never appear in the answer")
    forbidden: List[EvidenceRef] = Field(default_factory=list, description="named traps that must never be retrieved or cited")
    expected_citations: List[str] = Field(default_factory=list, description="refs; the answer must cite at least one of them")
    expected_quotes: Dict[str, List[str]] = Field(default_factory=dict, repr=False, description="ref -> quotes a citation should carry")
    expected_refusal_reasons: List[str] = Field(default_factory=list, description="acceptable refusal codes")
    conflict: Optional[ConflictSpec] = None
    attributions: List[Attribution] = Field(default_factory=list)
    related_documents: List[List[str]] = Field(default_factory=list, description="document keys that may be cited in one claim")
    partial_expected: bool = False
    max_claims: Optional[int] = Field(None, ge=1, le=20)
    confidence_ceiling: Literal["low", "medium"] = Field("medium", description="'high' is refused until an entailment check exists")
    latency_budget_ms: Optional[int] = Field(None, ge=1)
    scope: ScopeSpec
    filters: Dict[str, Any] = Field(default_factory=dict)
    fault: Literal["none", "generation_unavailable", "retrieval_unavailable"] = "none"
    origin: Literal["seed", "lawyer"] = "seed"
    review: Review = Field(default_factory=Review)
    notes: Optional[str] = Field(None, max_length=4000, repr=False, description="notes for the reviewing lawyer")

    @field_validator("categories")
    @classmethod
    def known_categories(cls, value: List[str]) -> List[str]:
        unknown = sorted(set(value) - set(CATEGORIES))
        if unknown:
            raise ValueError(f"unknown categories {unknown}")
        return sorted(set(value), key=value.index)

    @field_validator("key_facts", "required_evidence", "forbidden_facts")
    @classmethod
    def no_blank_entries(cls, value: List[str]) -> List[str]:
        if any(not item.strip() for item in value):
            raise ValueError("entries must not be blank")
        return [item.strip() for item in value]

    @field_validator("filters")
    @classmethod
    def valid_filters(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        FiltersIn(**value)  # the same validation the API applies
        return value

    @model_validator(mode="after")
    def consistent(self) -> "GoldenQuestion":
        refs = [s.ref for s in self.sources]
        if len(refs) != len(set(refs)) or set(refs) & {f.ref for f in self.forbidden}:
            raise ValueError("evidence refs must be unique within a question")
        dangling = (set(self.expected_citations) | set(self.expected_quotes) | set(self.conflict.sides if self.conflict else ())) - set(refs)
        if dangling:
            raise ValueError(f"citation, quote or conflict refs {sorted(dangling)} are not in sources")
        self._check_status()
        if self.language not in ("unknown",) and self.language not in self.categories:
            raise ValueError("the language must also be listed as a category")
        return self

    def _check_status(self) -> None:
        refusal = self.expected_status in REFUSAL_STATUSES
        if refusal:
            if not self.expected_refusal_reasons:
                raise ValueError("a refusal question needs expected_refusal_reasons")
            unknown = [r for r in self.expected_refusal_reasons if r not in REFUSALS or r not in REASON_FAMILY[self.expected_status]]
            if unknown:
                raise ValueError(f"refusal reasons {unknown} do not fit expected_status {self.expected_status}")
            if self.expected_citations or self.key_facts:
                raise ValueError("a refusal question expects no citations and no key facts")
        else:
            if self.expected_refusal_reasons:
                raise ValueError("an answered or conflicting question has no refusal reason")
            if not self.sources:
                raise ValueError("an answered or conflicting question needs sources")
        if (self.expected_status == "conflicting") != (self.conflict is not None):
            raise ValueError("a conflict spec is required exactly when expected_status is 'conflicting'")
        if self.expected_status == "unavailable" and self.fault == "none":
            raise ValueError("an 'unavailable' question needs a fault to inject")

    @property
    def refs(self) -> Dict[str, EvidenceRef]:
        return {r.ref: r for r in self.sources}


class GoldenDataset(Strict):
    schema_version: Literal["a7.golden.1"]
    dataset_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{2,60}$")
    dataset_version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    origin: Literal["seed", "lawyer"]
    description: str = Field("", max_length=2000)
    questions: List[GoldenQuestion] = Field(..., min_length=1)

    @model_validator(mode="after")
    def unique_and_same_origin(self) -> "GoldenDataset":
        seen: Dict[str, int] = {}
        for q in self.questions:
            seen[q.id] = seen.get(q.id, 0) + 1
        duplicates = sorted(i for i, n in seen.items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate question ids {duplicates}")
        if any(q.origin != self.origin for q in self.questions):
            raise ValueError("every question must have the dataset's origin")
        return self
