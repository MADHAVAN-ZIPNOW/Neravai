"""The single Lawyer AI chat:
- POST /api/chat/intent  what one message wants: draft a petition, ask the documents, or general conversation (no mode switch);
- POST /api/chat/reply   a reply from Claude that sees the recent conversation (greetings, follow-ups, legal knowledge) and, with chat_id,
                         the documents the user attached in that chat (read as text; no ingestion, no search).
"""
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.db.usage_repo import record_event
from app.petition.services.claude_petition_client import use_model
from app.petition.services.petition_llm_client import PetitionLlmError
from app.services import chat_uploads
from app.services.chat_intent import claude_router, classify
from app.services.general_chat import reply_with_source

router = APIRouter(prefix="/api/chat", tags=["chat"])


class IntentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    drafting: bool = Field(False, description="a petition is in progress in this chat")
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None
    fast: bool = Field(False, description="voice mode: clear messages are decided by the rules, with no Claude call")


class IntentResponse(BaseModel):
    intent: str
    source: str


class Turn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., max_length=20000)


class ReplyRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    history: List[Turn] = Field(default_factory=list, max_length=40)
    petition: Optional[str] = Field(None, max_length=300, description="the petition in progress, e.g. 'divorce, Family Court Chennai'")
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None
    fast: bool = Field(False, description="voice mode: a short spoken-style reply with low effort and fewer web steps")
    chat_id: Optional[int] = Field(None, ge=1, description="answer from the documents attached in this chat (the caller's own chat only)")


class ReplyResponse(BaseModel):
    reply: str
    source: Literal["web", "model"] = Field("model", description="web: Claude searched the web for this reply; model: Claude's own knowledge")


@router.post("/intent", response_model=IntentResponse)
def chat_intent(request: IntentRequest, user: dict = Depends(current_user)) -> IntentResponse:
    use_model(request.model)
    if request.fast:  # only the voice mode sends fast=true: one voice message
        record_event(user["username"], "voice_session")
    if request.fast:  # decide clear messages by the rules first, so the Claude router is not even set up for them
        intent, source = classify(request.message, request.drafting, None, fast=True)
        if source == "rules":
            return IntentResponse(intent=intent, source=source)
    intent, source = classify(request.message, request.drafting, claude_router())
    return IntentResponse(intent=intent, source=source)


@router.post("/reply", response_model=ReplyResponse)
def chat_reply(request: ReplyRequest, user: dict = Depends(current_user)) -> ReplyResponse:
    use_model(request.model)
    documents = None
    if request.chat_id is not None:  # a question about the documents attached in this chat: only the caller's own
        try:
            documents = chat_uploads.documents_for_prompt(user["username"], request.chat_id)
        except chat_uploads.ChatNotFound:
            raise HTTPException(404, "chat not found") from None
        if not documents:
            raise HTTPException(409, "No document is attached in this chat any more (attached documents are forgotten after a few hours). "
                                     "Attach it again.")
    try:
        answer, source = reply_with_source(request.message, [t.model_dump() for t in request.history], request.petition, fast=request.fast,
                                           documents=documents)
    except PetitionLlmError as error:  # the Claude client raises the same error family the petition chat uses; no text in the message
        raise HTTPException(503, str(error)) from None
    record_event(user["username"], "question_asked")
    if documents:
        chat_uploads.record_question(user["username"], request.chat_id)
    return ReplyResponse(reply=answer, source=source)
