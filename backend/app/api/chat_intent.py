"""POST /api/chat/intent: what one chat message wants (draft a petition, or ask the documents), so the chat needs no mode switch."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.services.chat_intent import claude_router, classify

router = APIRouter(prefix="/api/chat", tags=["chat"])


class IntentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    drafting: bool = Field(False, description="a petition is in progress in this chat")


class IntentResponse(BaseModel):
    intent: str
    source: str


@router.post("/intent", response_model=IntentResponse)
def chat_intent(request: IntentRequest, _user: dict = Depends(current_user)) -> IntentResponse:
    intent, source = classify(request.message, request.drafting, claude_router())
    return IntentResponse(intent=intent, source=source)
