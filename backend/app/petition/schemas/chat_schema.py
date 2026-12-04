"""Pydantic v2 schemas for the chat, case and document endpoints."""
import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.petition.schemas.template_select_schema import TemplateSummary


class CreateChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Optional[str] = Field(default=None, max_length=120)


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=8000)
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None  # the Claude model picked under the chat box


class CaseEditRequest(BaseModel):
    """changes maps template field keys (or petition_type, jurisdiction, language) to new values."""
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any] = Field(min_length=1, max_length=80)


class SelectTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: uuid.UUID


class ChatSummary(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    title: str
    updated_at: datetime


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant", "system"]
    content: str
    created_at: datetime


class FieldView(BaseModel):
    """One template field as the case panel shows it."""
    key: str
    label_en: str
    label_ta: str
    type: str
    required: bool
    missing: bool
    value: Any = None
    options: list[str] = Field(default_factory=list)  # allowed values for an enum field
    group: Literal["chat", "form"] = "form"  # "chat": the lawyer can give it by typing; "form": Edit case details


class CaseView(BaseModel):
    id: uuid.UUID
    status: str
    petition_type: Optional[str]
    jurisdiction: Optional[str]
    language: Optional[str]
    template: Optional[TemplateSummary]
    template_status: Optional[str]
    template_options: list[TemplateSummary]
    fields: list[FieldView]
    missing: list[str]
    date_problems: list[str]
    can_generate: bool
    latest_document_id: Optional[uuid.UUID]


class ChatDetail(BaseModel):
    chat: ChatSummary
    messages: list[ChatMessageOut]
    case: CaseView


class SendMessageResponse(BaseModel):
    assistant_message: ChatMessageOut
    case: CaseView


class GenerateResponse(BaseModel):
    document_id: uuid.UUID
    status: Literal["draft", "reviewed", "approved"]
    download_url: str
    pending_sections: list[str]
    proofread: bool = False  # Claude proofread the petition before it was built (petition_proofreader)
    review_notes: list[str] = Field(default_factory=list)  # what Claude could not fix, for the lawyer to check
    template_fix_version: Optional[str] = None  # a new DRAFT version of the template with mistakes Claude fixed, for the admin to approve


class ModelStatus(BaseModel):
    reachable: bool
    model: str
    model_ready: bool
    message: str


class ClearResult(BaseModel):
    status: Literal["cleared"] = "cleared"


class GeneratedDocumentItem(BaseModel):
    document_id: uuid.UUID
    case_id: uuid.UUID
    chat_id: Optional[uuid.UUID] = None
    petition_type: Optional[str] = None
    template_name: str
    variant_label: Optional[str] = None
    template_version: str
    language: Optional[str] = None
    status: str
    petitioner_name: Optional[str] = None
    respondent_name: Optional[str] = None
    created_at: datetime


class GeneratedDocumentList(BaseModel):
    items: list[GeneratedDocumentItem]
    total: int
