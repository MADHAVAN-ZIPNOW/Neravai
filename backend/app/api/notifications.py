"""Notifications: GET /api/v1/notifications (the bell's list and unread count), POST /{id}/read, POST /read-all.

A notification is one of the signed-in user's own conversations with a saved answer (see app/services/notifications.py: no table of its own,
read state is a 'seen' row in the existing chat messages). Every route needs a login but NOT the uploader role, like Answer History. Nobody ever
sees or changes another user's notification (a stranger's id answers 404, the same as an id that does not exist).
"""
from datetime import datetime
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth import current_user
from app.petition.api.assistant_deps import assistant_errors
from app.petition.api.template_deps import get_session
from app.search.access import scope_for_user
from app.services import answer_history, legal_issues, notifications

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: str  # a chat notification: the conversation (opens as /assistant?chat=<id>); a legal-issue update: "issue:<n>"
    title: str  # the conversation title, or the issue name
    kind: Literal["ask", "chat", "issue"]
    question: str  # the latest question, or the headline of the legal development
    preview: str  # the answer preview, or the summary of what changed
    hidden: bool  # the answer used a source the user can no longer open: no text of it is shown
    at: datetime
    unread: bool
    category: Optional[str] = None  # issue updates: Judgment, Order, Hearing, Petition, Government action, Status change
    source_url: Optional[str] = None  # issue updates: the page that confirms the development
    source_name: Optional[str] = None
    published_at: Optional[str] = None  # issue updates: the publication date (YYYY-MM-DD)


class NotificationsOut(BaseModel):
    items: List[NotificationOut]
    unread: int


class UnreadOut(BaseModel):
    unread: int


@router.get("", response_model=NotificationsOut)
def list_notifications(limit: int = Query(20, ge=1, le=notifications.MAX_ITEMS), session: Session = Depends(get_session),
                       user: dict = Depends(current_user)) -> Any:
    with assistant_errors():
        return notifications.list_notifications(session, user["username"], scope_for_user(user), limit)


@router.post("/read-all", response_model=UnreadOut)
def read_all(session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    with assistant_errors():
        notifications.mark_all_read(session, user["username"])
        return {"unread": notifications.unread_count(session, user["username"])}


@router.post("/{conversation}/read", response_model=UnreadOut)
def read_one(conversation: str, session: Session = Depends(get_session), user: dict = Depends(current_user)) -> Any:
    if conversation.startswith("issue:"):  # a legal-issue update
        update_id = answer_history.parse_id(conversation[len("issue:"):])
        if update_id is None or not legal_issues.mark_read(user["username"], update_id):
            raise HTTPException(404, "Not found")
        return {"unread": notifications.unread_count(session, user["username"])}
    chat_id = answer_history.parse_chat_id(conversation)
    if chat_id is None:
        raise HTTPException(404, "Not found")
    with assistant_errors():
        notifications.mark_read(session, user["username"], chat_id)
        return {"unread": notifications.unread_count(session, user["username"])}
