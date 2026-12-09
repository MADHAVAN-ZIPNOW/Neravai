"""POST /api/chat/voice: a quick spoken-style reply for the mobile app's live voice mode.

The normal chat route first classifies the message with Claude, may search the web and can take a minute: far too slow to talk to. This route
goes straight to the fast model with no tools, asks for two or three plain sentences with no markup, and answers in the language the user
spoke (English or Tamil). It does not read the user's case files: a question about those belongs in the normal chat.
Nothing sent or received is logged.
"""
import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.db.usage_repo import record_event
from app.core.claude_subscription import ClaudeCallError, final_result, run_sync, sdk_query, subscription_options
from app.services.voice_session import get_session

router = APIRouter(prefix="/api/chat", tags=["chat"])

MODEL = "claude-haiku-5-5"
TIMEOUT_S = 40.0
MAX_TURNS_IN_HISTORY = 8
MAX_TURN_CHARS = 1500
MAX_REPLY_CHARS = 1200
SYSTEM = (
    "You are the voice of Neravai, talking with an advocate in Tamil Nadu, India. Your answer will be read aloud, so: reply in two or three short, "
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


@router.post("/voice", response_model=VoiceResponse,
        summary="Get a spoken-style reply",
        description="Returns a short two-or-three sentence reply for live voice mode from the fast Claude model with no tools, in the language the user spoke (English or Tamil). Any signed-in user may call it; inputs are the message and recent history. Answers 503 if Claude times out, fails or gives no answer, 401 if not signed in and 422 for an invalid body. It does not read case files and nothing sent or received is logged.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid request body"}, "503": {"description": "Claude timed out, failed or gave no answer"}})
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


class VoiceStreamRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    reset: bool = Field(False, description="start a fresh conversation (the first question of a voice session)")


@router.post("/voice/stream",
        summary="Stream a spoken-style reply",
        description="Streams the spoken-style answer as server-sent events: `data: {\"t\": \"words\"}` per piece, then `data: {\"done\": true}` (or `{\"error\": \"...\"}`). Any signed-in user may call it; it uses the user's warm session, so the first words arrive in about a second after the first question. Set reset to start a fresh conversation; answers 401 if not signed in and 422 for an invalid body.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "422": {"description": "Invalid request body"}})
async def voice_stream(request: VoiceStreamRequest, user: dict = Depends(current_user)) -> StreamingResponse:
    """The spoken-style answer streamed as server-sent events: `data: {"t": "words"}` per piece, then `data: {"done": true}` (or `{"error": "..."}`).
    Uses the user's warm session, so the first words arrive in about a second after the first question."""
    record_event(user["username"], "voice_session")   # one spoken question on the web voice screen counts as a voice interaction
    session = get_session(user["username"], reset=request.reset)

    def event(payload: dict) -> str:
        return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"

    async def events():
        try:
            async for piece in session.ask(request.message):
                yield event({"t": piece})
            yield event({"done": True})
        except Exception as error:  # noqa: BLE001 - the app shows a plain message; only the type goes out
            yield event({"error": type(error).__name__})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/voice/warm",
        summary="Warm up voice session",
        description="Starts the user's warm voice session ahead of time (the app calls this when it opens), so the first greeting or spoken question does not pay the few seconds it takes to start the Claude process. Any signed-in user may call it; answers 401 if not signed in.",
        responses={"401": {"description": "Sign-in missing or invalid"}})
async def voice_warm(user: dict = Depends(current_user)) -> dict:
    """Starts the user's warm voice session ahead of time (the app calls this when it opens), so the first greeting or spoken question does not
    pay the few seconds it takes to start the Claude process."""
    get_session(user["username"])
    return {"ok": True}
