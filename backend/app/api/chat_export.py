"""POST /api/exports/chat: the file-generation service behind the chat's Export button (PDF, Word or CSV)."""
import logging
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app.api.auth import current_user
from app.services import chat_export
from app.services.chat_export import ExportError, Filters, Turn

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/exports", tags=["export"], dependencies=[Depends(current_user)])


class TurnIn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=60000)
    at: Optional[str] = None
    source: Optional[Literal["docs", "web", "model"]] = None


class FiltersIn(BaseModel):
    roles: list[Literal["user", "assistant"]] = Field(default_factory=lambda: ["user", "assistant"], min_length=1)
    since: Optional[str] = None
    until: Optional[str] = None
    contains: Optional[str] = Field(default=None, max_length=200)
    include_metadata: bool = True

    @field_validator("since", "until")
    @classmethod
    def must_be_a_date(cls, value: Optional[str]) -> Optional[str]:
        if value and chat_export.parse_time(value) is None:
            raise ValueError("must be an ISO date such as 2026-11-28 or 2026-11-28T10:30:00")
        return value or None


class ExportChatRequest(BaseModel):
    format: Literal["pdf", "docx", "csv"]
    title: str = Field(default="Lawyer AI Chat", min_length=1, max_length=200)
    turns: list[TurnIn] = Field(max_length=2000)
    filters: FiltersIn = Field(default_factory=FiltersIn)


@router.post("/chat")
def export_chat(request: ExportChatRequest) -> Response:
    turns = [Turn(t.role, t.text, t.at, t.source) for t in request.turns]
    try:
        data, media_type, filename = chat_export.export_chat(request.format, request.title, turns, Filters(**request.filters.model_dump()))
    except ExportError as error:
        log.warning("chat export failed: %s (%s)", error, error.__cause__)
        raise HTTPException(status_code=400, detail=str(error))
    return Response(content=data, media_type=media_type,
                    headers={"Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"})
