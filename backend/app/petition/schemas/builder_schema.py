"""Pydantic v2 schemas for the template builder endpoints. Nothing here carries a client's facts: the draft template
holds only variables, and the report holds only counts, types and a one-letter preview of each removed fact."""
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Decision = Literal["new_template", "new_version", "new_variant"]


class BuildSummary(BaseModel):
    id: int
    source_name: str
    status: str
    stage: Optional[str]
    progress: int
    created_by: str
    created_at: datetime
    finished_at: Optional[datetime]
    error_message: Optional[str]
    confidence: Optional[float]
    recommendation: Optional[str]
    petition_type: Optional[str]
    decision: Optional[str]
    template_id: Optional[int]


class BuildList(BaseModel):
    items: list[BuildSummary]
    total: int


class BuildEvent(BaseModel):
    stage: str
    status: str
    detail: Optional[str]
    duration_ms: Optional[int]
    created_at: datetime


class DraftSection(BaseModel):
    section_id: str
    section_name: str
    section_type: str
    text: str
    variables: list[str]


class DraftField(BaseModel):
    field_key: str
    field_label: str
    field_type: str
    is_required: bool
    sensitive: bool


class BuildDetail(BuildSummary):
    report: dict[str, Any]
    sections: list[DraftSection]
    fields: list[DraftField]
    events: list[BuildEvent]
    decisions: dict[str, Any]
    final_name: Optional[str]
    final_version: Optional[str]


class BuildEditRequest(BaseModel):
    """What the lawyer may change before saving. Anything left out stays as it is."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Optional[Decision] = None
    base_template_id: Optional[int] = Field(default=None, ge=1)
    variant_label: Optional[str] = Field(default=None, max_length=80)
    variant_description: Optional[str] = Field(default=None, max_length=300)
    petition_type: Optional[str] = Field(default=None, max_length=80, pattern=r"^[a-z][a-z0-9_]{2,79}$")
    jurisdiction: Optional[str] = Field(default=None, max_length=120)
    language: Optional[Literal["Tamil", "English", "tamil", "english"]] = None


class SaveBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["draft", "ready_for_legal_review"] = "draft"


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Optional[str] = Field(default=None, max_length=300)


class VersionRef(BaseModel):
    template_id: int
    version: str
    status: str
    created_at: Optional[datetime] = None
    is_latest: bool = False


class VariantItem(BaseModel):
    variant_key: str
    label: str
    description: Optional[str]
    petition_type: str
    jurisdiction: str
    language: str
    latest_template_id: int
    versions: list[VersionRef]


class CatalogResponse(BaseModel):
    variants: list[VariantItem]
