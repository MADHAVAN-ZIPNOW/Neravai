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
from app.services.chat_intent import claude_router, classify
from app.services.general_chat import reply_with_sources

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


class Source(BaseModel):
    title: str
    url: str
    domain: str
    snippet: str = ""
    cited: bool = True


class ReplyResponse(BaseModel):
    reply: str
    sources: List[Source] = Field(default_factory=list, description="the pages behind the [n] markers in the reply, in order")


@router.post("/intent", response_model=IntentResponse, summary="Classify a chat message intent",
    description=(
        "Decides whether one message wants a petition drafted, a question about the documents, or general conversation. Any signed-in user; send the message, whether a petition is in progress and an optional model."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "Invalid request body."}})
def chat_intent(request: IntentRequest, _user: dict = Depends(current_user)) -> IntentResponse:
    use_model(request.model)
    intent, source = classify(request.message, request.drafting, claude_router())
    return IntentResponse(intent=intent, source=source)


@router.post("/reply", response_model=ReplyResponse, summary="Get a general chat reply",
    description=(
        "Returns a general reply from Claude that sees the recent conversation, with numbered sources for the [n] markers. Any signed-in user; answers 503 when Claude cannot be reached."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "Invalid request body."}, 503: {"description": "Claude is unavailable."}})
def chat_reply(request: ReplyRequest, _user: dict = Depends(current_user)) -> ReplyResponse:
    use_model(request.model)
    try:
        answer, sources = reply_with_sources(request.message, [t.model_dump() for t in request.history], request.petition)
    except PetitionLlmError as error:  # the Claude client raises the same error family the petition chat uses; no text in the message
        raise HTTPException(503, str(error)) from None
    return ReplyResponse(reply=answer, sources=[Source(**x) for x in sources])
