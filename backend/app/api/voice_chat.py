"""POST /api/chat/voice: a quick spoken-style reply for the mobile app's live voice mode.

The normal chat route first classifies the message with Claude, may search the web and can take a minute: far too slow to talk to. This route
goes straight to the fast model with no tools, asks for two or three plain sentences with no markup, and answers in the language the user
spoke (English or Tamil). It does not read the user's case files: a question about those belongs in the normal chat.
Nothing sent or received is logged.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.core.claude_subscription import ClaudeCallError, final_result, run_sync, sdk_query, subscription_options

router = APIRouter(prefix="/api/chat", tags=["chat"])

MODEL = "claude-haiku-5-5"
TIMEOUT_S = 40.0
MAX_TURNS_IN_HISTORY = 8
MAX_TURN_CHARS = 1500
MAX_REPLY_CHARS = 1200
SYSTEM = (
    "You are the voice of Lawyer AI, talking with an advocate in Tamil Nadu, India. Your answer will be read aloud, so: reply in two or three short, "
    "plain sentences; no lists, no headings, no markdown, no links, no citations; say numbers and section names the way a person would say them. "
    "Reply in the language the user spoke: Tamil if they spoke Tamil, otherwise English. Be direct and warm. "
    "If the question needs their own case files or a drafted petition, say in one sentence that they should ask it in the chat screen. "
    "If you are not sure of a legal point, say so briefly instead of guessing."
)


class Turn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., max_length=MAX_TURN_CHARS)


class VoiceRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[Turn] = Field(default_factory=list, max_length=40)


class VoiceResponse(BaseModel):
    reply: str


@router.post("/voice", response_model=VoiceResponse)
def voice_reply(request: VoiceRequest, _user: dict = Depends(current_user)) -> VoiceResponse:
    lines = [f"{'User' if t.role == 'user' else 'Assistant'}: {t.content}" for t in request.history[-MAX_TURNS_IN_HISTORY:]]
    lines += [f"User: {request.message}", "Assistant:"]
    options = subscription_options(MODEL, SYSTEM, "low", tools=(), max_turns=2)
    try:
        result = final_result(run_sync(sdk_query, "\n\n".join(lines), options, TIMEOUT_S))
    except ClaudeCallError as error:
        raise HTTPException(503, "Claude took too long to answer" if error.timeout else f"Claude did not answer ({error.code})") from None
    text = result.result.strip() if isinstance(result.result, str) else ""
    if not text:
        raise HTTPException(503, "Claude did not give an answer to that")
    return VoiceResponse(reply=text[:MAX_REPLY_CHARS])
