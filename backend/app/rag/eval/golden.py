"""Golden question models. A question counts as ground truth only after a lawyer approves it (reviewer and time recorded)."""
import hashlib
import json
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

Language = Literal["english", "tamil", "mixed"]
ReviewStatus = Literal["draft", "approved", "rejected", "needs_revision"]
Difficulty = Literal["easy", "medium", "hard"]
# Tags that select the per-category reports.
TAGS = ("case_number", "date", "party_judge", "statute", "filtered", "duplicate_heavy")


class RelevanceLabel(BaseModel):
    """Evidence for a question, anchored to the document (not to a chunk id, which changes when a document is reprocessed)."""
    document_key: str = Field(..., min_length=1, description="documents.logical_key")
    page_start: int = Field(..., ge=1)
    page_end: int = Field(..., ge=1)
    evidence_quote: Optional[str] = Field(None, description="text that must appear in the evidence chunk; confirms the pages")
    grade: Literal[1, 2] = Field(2, description="2 answers the question, 1 is related")

    @model_validator(mode="after")
    def pages_in_order(self) -> "RelevanceLabel":
        if self.page_end < self.page_start:
            raise ValueError("page_end must not be before page_start")
        return self


class GoldenQuestion(BaseModel):
    question_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=3, max_length=2000)
    language: Language
    intent: str = Field(..., min_length=1, max_length=60)
    expected_answer_summary: Optional[str] = None
    expected_facts: List[str] = Field(
        default_factory=list,
        description="facts a correct answer must contain, written or approved by a lawyer: a PROXY for answer correctness, not full ground truth")
    required_entities: List[str] = Field(default_factory=list)
    required_filters: Dict[str, Any] = Field(default_factory=dict)
    acceptable_refusal: bool = False
    difficulty: Difficulty = "medium"
    tags: List[str] = Field(default_factory=list)
    origin: Literal["drafted", "lawyer"] = "drafted"
    review_status: ReviewStatus = "draft"
    reviewer: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_comment: Optional[str] = None
    notes: Optional[str] = None
    labels: List[RelevanceLabel] = Field(default_factory=list)

    @field_validator("expected_facts")
    @classmethod
    def facts_not_blank(cls, value: List[str]) -> List[str]:
        cleaned = [fact.strip() for fact in value]
        if any(not fact for fact in cleaned):
            raise ValueError("expected_facts must not contain empty entries")
        return cleaned

    @field_validator("tags")
    @classmethod
    def known_tags(cls, value: List[str]) -> List[str]:
        unknown = [t for t in value if t not in TAGS]
        if unknown:
            raise ValueError(f"unknown tag(s) {unknown}; use {', '.join(TAGS)}")
        return value

    @model_validator(mode="after")
    def review_is_complete(self) -> "GoldenQuestion":
        if self.review_status in ("approved", "rejected") and not (self.reviewer and self.reviewer.strip() and self.reviewed_at):
            raise ValueError("an approved or rejected question needs a reviewer and a review time")
        if self.review_status == "approved" and not self.labels and not self.acceptable_refusal:
            raise ValueError("an approved question needs relevance labels, unless a refusal is the acceptable answer")
        return self

    @property
    def usable(self) -> bool:
        return self.review_status == "approved"


def dataset_hash(questions: List[GoldenQuestion]) -> str:
    """Fingerprint of the approved questions and their labels, to tell whether two runs used the same data."""
    parts = [json.dumps({"id": q.question_id, "q": q.question, "filters": q.required_filters, "facts": q.expected_facts, "labels": [
        [l.document_key, l.page_start, l.page_end, l.grade, l.evidence_quote or ""] for l in q.labels]}, sort_keys=True,
        ensure_ascii=False) for q in sorted(questions, key=lambda q: q.question_id) if q.usable]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]
