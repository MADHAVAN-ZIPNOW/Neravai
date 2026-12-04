"""Pydantic v2 schemas for the template builder endpoints. Nothing here carries a client's facts: the draft template
holds only variables, and the report holds only counts, types and a one-letter preview of each removed fact."""
import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Decision = Literal["new_template", "new_version", "new_variant"]


class BuildSummary(BaseModel):
    id: uuid.UUID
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
    template_id: Optional[uuid.UUID]
    batch_id: Optional[uuid.UUID] = None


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
    edited: bool = False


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
    base_template_id: Optional[uuid.UUID] = None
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
    template_id: uuid.UUID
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
    latest_template_id: uuid.UUID
    versions: list[VersionRef]


class CatalogResponse(BaseModel):
    variants: list[VariantItem]


class FormatInfo(BaseModel):
    kind: str
    label: str
    extensions: list[str]


class UploadLimits(BaseModel):
    """What the upload accepts: the screen reads these instead of hard-coding them."""
    max_file_mb: int
    max_files_per_batch: int
    files_per_request: int
    max_zip_mb: int
    max_zip_members: int
    formats: list[FormatInfo]


class BatchAccepted(BaseModel):
    build: BuildSummary
    notes: list[str]


class BatchDuplicate(BaseModel):
    file_name: str
    existing_build_id: uuid.UUID
    reason: str


class BatchRejected(BaseModel):
    file_name: str
    reason: str


class BatchUploadResult(BaseModel):
    batch_id: uuid.UUID
    accepted: list[BatchAccepted]
    duplicates: list[BatchDuplicate]
    rejected: list[BatchRejected]


class RefinedGroup(BaseModel):
    petition_type: str
    language: str
    builds: int
    common_sentences: int


class UnpackReport(BaseModel):
    """What was found inside an uploaded ZIP. The two lists are capped; the *_total numbers are the full counts."""
    found: int = 0
    accepted: int = 0
    duplicates_total: int = 0
    rejected_total: int = 0
    duplicates: list[BatchDuplicate] = Field(default_factory=list)
    rejected: list[BatchRejected] = Field(default_factory=list)


class ZipAccepted(BaseModel):
    batch_id: uuid.UUID
    unpack_status: Literal["queued"]


class BatchStatus(BaseModel):
    batch_id: uuid.UUID
    created_at: datetime
    closed: bool
    total: int
    queued: int
    running: int
    ready: int
    failed: int
    saved: int
    discarded: int
    refine_status: Literal["waiting", "running", "done", "not_needed"]
    refined_groups: list[RefinedGroup]
    unpack_status: Literal["none", "queued", "running", "done", "failed"]
    unpack_error: Optional[str]
    unpack: UnpackReport


class SectionEditRequest(BaseModel):
    """The new text of one section."""
    model_config = ConfigDict(extra="forbid")
    text: str
