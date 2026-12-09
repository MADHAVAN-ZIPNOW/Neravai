"""Answer History: GET /api/v1/history (list, search, filter, page), POST (new conversation), GET/PATCH/DELETE /api/v1/history/{id}, GET/POST/DELETE /api/v1/history/{id}/share, and the public GET /api/v1/shared/{token}.

A conversation is one of the signed-in user's own chats (see app/services/answer_history.py: no table of its own). Every route needs a login but NOT
the uploader role, so a viewer has a history of their own too; nobody ever sees another user's conversation (a stranger's id answers 404, the same
as an id that does not exist). Sharing: the owner makes, replaces or stops a read-only link (/{id}/share); the link itself is GET /api/v1/shared/{token}, the only public route. Stored document answers are rechecked against the user's document access on every read.
"""
from datetime import datetime
import uuid
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.api.auth import current_user
from app.petition.api.assistant_deps import assistant_errors
from app.petition.api.template_deps import get_session
from app.petition.services import chat_service
from app.search.access import scope_for_user
from app.services import answer_history

router = APIRouter(prefix="/api/v1/history", tags=["history"])
shared_router = APIRouter(prefix="/api/v1/shared", tags=["history"])  # the ONE route here that needs no login: it is the link itself

Kind = Literal["ask", "chat", "draft"]


class ConversationSummaryOut(BaseModel):
    id: str
    title: str
    kinds: List[Kind]
    pinned: bool
    updated_at: datetime
    snippet: Optional[str] = None
    matched_in: Optional[Literal["title", "question", "answer"]] = None


class HistoryPageOut(BaseModel):
    items: List[ConversationSummaryOut]
    total: int


class TurnOut(BaseModel):
    id: str
    kind: Kind
    at: datetime
    question: str
    answer: Optional[dict] = None  # a document answer, as POST /api/v1/rag/answers returned it (citations included); a refusal if access was lost
    reply: Optional[str] = None
    error: Optional[str] = None


class ConversationOut(ConversationSummaryOut):
    turns: List[TurnOut]


class CreatedOut(BaseModel):
    id: str
    title: str


class PatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(None, max_length=answer_history.MAX_TITLE)
    pinned: Optional[bool] = None

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("the title cannot be empty")
        return value

    @model_validator(mode="after")
    def something_to_change(self) -> "PatchBody":
        if self.title is None and self.pinned is None:
            raise ValueError("send a title or pinned")
        return self


def conversation_id(value: str) -> uuid.UUID:
    parsed = answer_history.parse_chat_id(value)
    if parsed is None:
        raise HTTPException(404, "Not found")
    return parsed


@router.get("", response_model=HistoryPageOut)
def list_conversations(q: str = Query("", max_length=200), filter: Literal["all", "ask", "chat", "draft", "pinned"] = "all",
                       date_from: Optional[datetime] = Query(None, alias="from"), date_to: Optional[datetime] = Query(None, alias="to"),
                       limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                       session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    with assistant_errors():
        items, total = answer_history.list_history(session, user["username"], scope_for_user(user), q=q, kind=filter,
                                                    date_from=date_from, date_to=date_to, limit=limit, offset=offset)
    return {"items": items, "total": total}


@router.post("", response_model=CreatedOut, status_code=201)
def create_conversation(session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    """A new conversation to ask in (the existing chat creation: an empty chat of the user is reused, so these never pile up)."""
    with assistant_errors():
        chat = chat_service.create_chat(session, user["username"], None)
    return {"id": str(chat.id), "title": chat.title}


@router.get("/{conversation}", response_model=ConversationOut)
def get_conversation(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    chat_id = conversation_id(conversation)
    with assistant_errors():
        return answer_history.get_conversation(session, user["username"], chat_id, scope_for_user(user))


@router.patch("/{conversation}", response_model=ConversationSummaryOut)
def update_conversation(conversation: str, body: PatchBody, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    chat_id = conversation_id(conversation)
    with assistant_errors():
        if body.title is not None:
            answer_history.rename(session, user["username"], chat_id, body.title)
        if body.pinned is not None:
            answer_history.set_pinned(session, user["username"], chat_id, body.pinned)
        detail = answer_history.get_conversation(session, user["username"], chat_id, scope_for_user(user))
    return {key: value for key, value in detail.items() if key != "turns"}


@router.delete("/{conversation}", status_code=204)
def delete_conversation(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> None:
    chat_id = conversation_id(conversation)
    with assistant_errors():
        answer_history.delete_conversation(session, user["username"], chat_id)


# ---- sharing -----------------------------------------------------------------------------------------------------------------------------

class ShareOut(BaseModel):
    shared: bool
    token: Optional[str] = None  # the link is /shared/<token> on the website; only the owner ever sees it here
    shared_at: Optional[datetime] = None


class SharedTurnOut(BaseModel):
    id: str
    kind: Kind
    at: datetime
    question: str
    answer: Optional[dict] = None  # source NAMES only: no quote of any document
    reply: Optional[str] = None
    error: Optional[str] = None


class SharedOut(BaseModel):
    title: str
    shared_at: datetime
    turns: List[SharedTurnOut]


@router.get("/{conversation}/share", response_model=ShareOut)
def get_share(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    chat_id = conversation_id(conversation)
    with assistant_errors():
        return answer_history.share_status(session, user["username"], chat_id)


@router.post("/{conversation}/share", response_model=ShareOut)
def create_share(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    """Creates the link (or a new one, which replaces and stops the old one) for the conversation as it is now."""
    chat_id = conversation_id(conversation)
    try:
        with assistant_errors():
            return answer_history.create_share(session, user["username"], chat_id)
    except answer_history.NothingToShare:
        raise HTTPException(422, "There is nothing to share yet: ask a question first") from None


@router.delete("/{conversation}/share", status_code=204)
def stop_sharing(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> None:
    chat_id = conversation_id(conversation)
    with assistant_errors():
        answer_history.revoke_share(session, user["username"], chat_id)


@shared_router.get("/{token}", response_model=SharedOut)
def read_shared(token: str, response: Response, session: Session = Depends(get_session)) -> Any:
    """Public and read-only: whoever holds the link sees the questions, answers and source names as they were when it was created. Every failure is
    the same 404, so a link cannot be probed. Search engines and caches are told to keep away."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "no-referrer"
    with assistant_errors():
        return answer_history.get_shared(session, token)
