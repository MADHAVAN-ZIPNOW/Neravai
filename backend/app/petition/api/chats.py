"""Chat endpoints. A signed-in user (admin or uploader) sees and changes only their own chats."""
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.petition.api.assistant_deps import assistant_errors, get_ollama
from app.api.auth import require_upload
from app.petition.api.template_deps import get_session
from app.petition.schemas.chat_schema import (ChatDetail, ChatSummary, ClearResult, CreateChatRequest, ModelStatus,
                                     SendMessageRequest, SendMessageResponse)
from app.petition.services import chat_service
from app.petition.services.ollama_client import OllamaClient

router = APIRouter(prefix="/api", tags=["assistant"])


@router.get("/ai/status", response_model=ModelStatus)
def model_status(ollama: OllamaClient = Depends(get_ollama), user: dict = Depends(require_upload)) -> ModelStatus:
    """Is the local model running and installed? Used by the screen's loading / ready indicator."""
    return ModelStatus(**ollama.status())


@router.post("/chats", response_model=ChatSummary, status_code=201)
def create_chat(request: Optional[CreateChatRequest] = None, session: Session = Depends(get_session),
                user: dict = Depends(require_upload)) -> ChatSummary:
    with assistant_errors():
        return chat_service.create_chat(session, user["username"], request.title if request else None)


@router.get("/chats", response_model=list[ChatSummary])
def list_chats(session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> list[ChatSummary]:
    with assistant_errors():
        return chat_service.list_chats(session, user["username"])


@router.get("/chats/{chat_id}", response_model=ChatDetail)
def get_chat(chat_id: int, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> ChatDetail:
    with assistant_errors():
        return chat_service.get_chat_detail(session, user["username"], chat_id)


@router.post("/chats/{chat_id}/messages", response_model=SendMessageResponse)
def send_message(chat_id: int, request: SendMessageRequest, session: Session = Depends(get_session),
                 ollama: OllamaClient = Depends(get_ollama), user: dict = Depends(require_upload)) -> SendMessageResponse:
    """Saves the message, extracts facts with the local model, picks a template, saves and returns the reply."""
    with assistant_errors():
        return chat_service.send_message(session, ollama, user["username"], chat_id, request.content)


@router.delete("/chats/{chat_id}/messages", response_model=ClearResult)
def clear_chat(chat_id: int, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> ClearResult:
    with assistant_errors():
        chat_service.clear_chat(session, user["username"], chat_id)
    return ClearResult()
