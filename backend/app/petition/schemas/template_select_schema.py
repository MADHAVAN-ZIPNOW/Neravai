"""Pydantic v2 schemas for template selection and the intake classifier."""
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class SelectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    petition_type: str = Field(min_length=1, max_length=120)
    jurisdiction: str = Field(min_length=1, max_length=120)
    language: str = Field(min_length=1, max_length=30)
    legal_ground: Optional[str] = Field(default=None, max_length=120)


class OlderVersion(BaseModel):
    template_id: uuid.UUID
    version: str


class TemplateSummary(BaseModel):
    template_id: uuid.UUID
    template_name: str
    version: str
    jurisdiction: str
    language: str
    file_path: Optional[str]
    variant_label: Optional[str] = None
    variant_description: Optional[str] = None
    older_versions: Optional[list[OlderVersion]] = None  # left out when there are none


SelectStatus = Literal["template_selected", "multiple_templates_found", "template_not_found",
                       "template_not_approved"]


class SelectResponse(BaseModel):
    """Only the fields that apply to the status are filled; the endpoint drops the empty ones."""
    status: SelectStatus
    match_level: Optional[Literal["exact", "state_fallback", "language_fallback", "type_fallback"]] = None
    template: Optional[TemplateSummary] = None
    templates: Optional[list[TemplateSummary]] = None
    message: Optional[str] = None
    available_templates: Optional[list[TemplateSummary]] = None


class ClassifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lawyer_request: str = Field(min_length=1, max_length=4000)
    existing_case_facts: Optional[str] = Field(default=None, max_length=20000)
    available_template_categories: Optional[list[str]] = Field(default=None, max_length=200)


class ClassifyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["template_match", "needs_clarification", "no_matching_template"]
    selected_category: Optional[str]
    confidence: float = Field(ge=0.0, le=1.0)
    petition_type: Optional[str]
    jurisdiction: Optional[str]
    language: Optional[Literal["tamil", "english", "mixed"]]
    legal_ground: Optional[str]
    relief_sought: Optional[str]
    matched_rules: list[str]
    missing_information: list[str]
    clarification_questions: list[str]
    reason: str
