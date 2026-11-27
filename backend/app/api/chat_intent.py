"""The single Lawyer AI chat:
- POST /api/chat/intent  what one message wants: draft a petition, ask the documents, or general conversation (no mode switch);
- POST /api/chat/reply   a general reply from Claude that sees the recent conversation (greetings, follow-ups, legal knowledge).
"""
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.petition.services.claude_petition_client import use_model
from app.petition.services.petition_llm_client import PetitionLlmError
from app.services import answer_history
from app.services.chat_intent import claude_router, classify
from app.services.general_chat import reply

router = APIRouter(prefix="/api/chat", tags=["chat"])


class IntentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    drafting: bool = Field(False, description="a petition is in progress in this chat")
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None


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
    conversation_id: Optional[str] = Field(None, max_length=64, description="one of the caller's own conversations (see /api/v1/history): the reply is saved in it")


class ReplyResponse(BaseModel):
    reply: str


@router.post("/intent", response_model=IntentResponse)
def chat_intent(request: IntentRequest, _user: dict = Depends(current_user)) -> IntentResponse:
    use_model(request.model)
    intent, source = classify(request.message, request.drafting, claude_router())
    return IntentResponse(intent=intent, source=source)


@router.post("/reply", response_model=ReplyResponse)
def chat_reply(request: ReplyRequest, user: dict = Depends(current_user)) -> ReplyResponse:
    use_model(request.model)
    try:
        answer = reply(request.message, [t.model_dump() for t in request.history], request.petition)
    except PetitionLlmError as error:  # the Claude client raises the same error family the petition chat uses; no text in the message
        raise HTTPException(503, str(error)) from None
    answer_history.record_turn(user["username"], request.conversation_id, "chat", request.message, answer)  # Answer History; never raises
    return ReplyResponse(reply=answer)
