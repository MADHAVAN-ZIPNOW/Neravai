"""Chat endpoints. A signed-in user (admin or uploader) sees and changes only their own chats."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.petition.api.assistant_deps import assistant_errors, get_petition_llm
from app.api.auth import require_upload
from app.petition.api.template_deps import get_session
from app.petition.schemas.chat_schema import (ChatDetail, ChatSummary, ClearResult, CreateChatRequest, ModelStatus,
                                     SendMessageRequest, SendMessageResponse)
from app.petition.services import chat_service
from app.petition.services.attachment_text import AttachmentError, read_attachment_text
from app.petition.services.claude_petition_client import use_model
from app.petition.services.petition_llm_client import PetitionLlmClient

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

router = APIRouter(prefix="/api", tags=["assistant"])


@router.get("/ai/status", response_model=ModelStatus,
             summary="Check the AI model status",
             description=(
                 "Reports whether the petition model is running and installed; the screen uses it for its loading and ready indicator. Available to uploaders and admins."))
def model_status(llm: PetitionLlmClient = Depends(get_petition_llm), user: dict = Depends(require_upload)) -> ModelStatus:
    """Is the local model running and installed? Used by the screen's loading / ready indicator."""
    return ModelStatus(**llm.status())


@router.post("/chats", response_model=ChatSummary, status_code=201,
             summary="Create a new chat",
             description=(
                 "Starts a chat owned by the signed-in user. The body is optional and may carry a title. Available to uploaders and admins."),
             responses={503: {"description": "The database is temporarily unavailable"}})
def create_chat(request: Optional[CreateChatRequest] = None, session: Session = Depends(get_session),
                user: dict = Depends(require_upload)) -> ChatSummary:
    with assistant_errors():
        return chat_service.create_chat(session, user["username"], request.title if request else None)


@router.get("/chats", response_model=list[ChatSummary],
             summary="List my chats",
             description=(
                 "Lists only the signed-in user's own chats. Available to uploaders and admins."),
             responses={503: {"description": "The database is temporarily unavailable"}})
def list_chats(session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> list[ChatSummary]:
    with assistant_errors():
        return chat_service.list_chats(session, user["username"])


@router.get("/chats/{chat_id}", response_model=ChatDetail,
             summary="Get a chat with its messages",
             description=(
                 "Returns one of the signed-in user's own chats. Available to uploaders and admins. Answers 404 if the chat is not theirs."),
             responses={404: {"description": "Chat not found"}, 503: {"description": "The database is temporarily unavailable"}})
def get_chat(chat_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> ChatDetail:
    with assistant_errors():
        return chat_service.get_chat_detail(session, user["username"], chat_id)


@router.post("/chats/{chat_id}/messages", response_model=SendMessageResponse,
             summary="Send a message in a chat",
             description=(
                 "Saves the message, extracts facts with the model, picks a template, saves and returns the reply. Available to uploaders and admins. Answers 404 for another user's chat, 502 if the model gives a bad answer and 503 if it is unavailable."),
             responses={404: {"description": "Chat not found"}, 502: {"description": "The model could not answer"}, 503: {"description": "The model or the database is unavailable"}})
def send_message(chat_id: uuid.UUID, request: SendMessageRequest, session: Session = Depends(get_session),
                 llm: PetitionLlmClient = Depends(get_petition_llm), user: dict = Depends(require_upload)) -> SendMessageResponse:
    """Saves the message, extracts facts with the local model, picks a template, saves and returns the reply."""
    use_model(request.model, llm)
    with assistant_errors():
        return chat_service.send_message(session, llm, user["username"], chat_id, request.content)


@router.delete("/chats/{chat_id}/messages", response_model=ClearResult,
             summary="Clear the messages of a chat",
             description=(
                 "Removes the messages of one of the signed-in user's own chats. Available to uploaders and admins. Answers 404 if the chat is not theirs."),
             responses={404: {"description": "Chat not found"}, 503: {"description": "The database is temporarily unavailable"}})
def clear_chat(chat_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> ClearResult:
    with assistant_errors():
        chat_service.clear_chat(session, user["username"], chat_id)
    return ClearResult()


@router.post("/chats/{chat_id}/attachment-text",
             summary="Read text from an attached file",
             description=(
                 "Reads the text of an attached file (multipart field file); nothing is stored and the screen puts the text in the message box for the user to check. Available to uploaders and admins. Returns text and was_cut; answers 404 for another user's chat and 413 above 10 MB."),
             responses={404: {"description": "Chat not found"}, 413: {"description": "The file is larger than 10 MB"}})
def attachment_text(chat_id: uuid.UUID, file: UploadFile = File(...), session: Session = Depends(get_session),
                    user: dict = Depends(require_upload)) -> dict:
    """Reads the text of an attached file. Nothing is stored; the screen puts the text in the message box for the user to check."""
    with assistant_errors():
        chat_service.get_chat_detail(session, user["username"], chat_id)  # the chat must be the caller's own
    data = file.file.read(MAX_ATTACHMENT_BYTES + 1)
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 10 MB")
    try:
        text, cut = read_attachment_text(data)
    except AttachmentError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    return {"text": text, "was_cut": cut}
