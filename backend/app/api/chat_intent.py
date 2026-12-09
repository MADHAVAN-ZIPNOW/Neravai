"""The single Lawyer AI chat:
- POST /api/chat/intent  what one message wants: draft a petition, ask the documents, or general conversation (no mode switch);
- POST /api/chat/reply   a general reply from Claude that sees the recent conversation (greetings, follow-ups, legal knowledge) and, with chat_id,
                         the documents the user attached in that chat (read as text; no ingestion, no search);
- POST /api/chat/export  a .pptx or .docx made locally from the text of a slides or document artifact Claude wrote in that reply.
"""
import uuid
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.db.usage_repo import record_event
from app.petition.services.claude_petition_client import use_model
from app.petition.services.petition_llm_client import PetitionLlmError
from app.search.access import scope_for_user
from app.services import answer_history
from app.services import artifact_export
from app.services import chat_uploads
from app.services.chat_intent import claude_router, classify
from app.services.general_chat import conversation_context_enabled, reply_full

INTENT_CONTEXT_TURNS = 2  # the router only needs to know what the last exchange was about
REPLY_CONTEXT_TURNS = 6  # turns, so at most 12 lines: what general_chat.transcript keeps
EXPORT_MAX_CHARS = 200_000
EXPORT_TYPES = {"pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

router = APIRouter(prefix="/api/chat", tags=["chat"])


class IntentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    drafting: bool = Field(False, description="a petition is in progress in this chat")
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None
    conversation_id: Optional[str] = Field(None, max_length=64, description="one of the caller's own conversations: its last turns help to route a short follow-up")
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
    conversation_id: Optional[str] = Field(None, max_length=64, description="one of the caller's own conversations (see /api/v1/history): the reply is saved in it")
    fast: bool = Field(False, description="voice mode: a short spoken-style reply with low effort and fewer web steps")
    chat_id: Optional[uuid.UUID] = Field(None, description="answer from the documents attached in this chat (the caller's own chat only)")


class Source(BaseModel):
    title: str
    url: str
    domain: str
    snippet: str = ""
    cited: bool = True


class ReplyResponse(BaseModel):
    reply: str
    sources: List[Source] = Field(default_factory=list, description="the pages behind the [n] markers in the reply, in order")
    source: Literal["web", "model"] = Field("model", description="web: Claude searched the web for this reply; model: Claude's own knowledge")


def server_context(user: dict, conversation_id: Optional[str], max_turns: int) -> List[dict]:
    """The last turns of the caller's own saved conversation (ownership and document access are checked in answer_history); [] without a
    conversation id, for a chat that is not theirs, on any failure, or with CHAT_CONVERSATION_CONTEXT=false."""
    if conversation_id is None or not conversation_context_enabled():
        return []
    return answer_history.recent_context(user["username"], conversation_id, scope_for_user(user), max_turns)


@router.post("/intent", response_model=IntentResponse, summary="Classify a chat message intent",
    description=(
        "Decides whether one message wants a petition drafted, a question about the documents, or general conversation. Any signed-in user; send the message, whether a petition is in progress and an optional model."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "Invalid request body."}})
def chat_intent(request: IntentRequest, user: dict = Depends(current_user)) -> IntentResponse:
    use_model(request.model)
    if request.fast:  # only the voice mode sends fast=true: one voice message
        record_event(user["username"], "voice_session")
        # voice: the rules alone decide (an unclear message takes their leaning), so no Claude round trip is spent on routing
        intent, source = classify(request.message, request.drafting, None, fast=True)
        return IntentResponse(intent=intent, source=source)
    context = server_context(user, request.conversation_id, INTENT_CONTEXT_TURNS)
    intent, source = classify(request.message, request.drafting, claude_router(), context)
    return IntentResponse(intent=intent, source=source)


@router.post("/reply", response_model=ReplyResponse, summary="Get a general chat reply",
    description=(
        "Returns a general reply from Claude that sees the recent conversation, with numbered sources for the [n] markers, and whether it came from the web or Claude's own knowledge. Any signed-in user; answers 503 when Claude cannot be reached."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "Invalid request body."}, 503: {"description": "Claude is unavailable."}})
def chat_reply(request: ReplyRequest, user: dict = Depends(current_user)) -> ReplyResponse:
    use_model(request.model)
    # the saved conversation is the authority when there is one; the history the browser sent is only the fallback (no saved turns yet)
    history = server_context(user, request.conversation_id, REPLY_CONTEXT_TURNS) or [t.model_dump() for t in request.history]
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
        answer, sources, source = reply_full(request.message, history, request.petition, fast=request.fast, documents=documents)
    except PetitionLlmError as error:  # the Claude client raises the same error family the petition chat uses; no text in the message
        raise HTTPException(503, str(error)) from None
    record_event(user["username"], "question_asked")
    if documents:
        chat_uploads.record_question(user["username"], request.chat_id)
    answer_history.record_turn(user["username"], request.conversation_id, "chat", request.message, answer)  # Answer History; never raises
    return ReplyResponse(reply=answer, sources=[Source(**x) for x in sources], source=source)


class ExportRequest(BaseModel):
    kind: Literal["pptx", "docx"]
    title: str = Field("", max_length=200)
    content: str = Field(..., min_length=1, max_length=EXPORT_MAX_CHARS, description="the Markdown text of a slides or document artifact")


@router.post("/export")
def chat_export(request: ExportRequest, _user: dict = Depends(current_user)) -> Response:
    """The file for the Download button of a slides or document artifact. The text is only written into the file (escaped); nothing is stored or logged."""
    try:
        data = (artifact_export.build_pptx if request.kind == "pptx" else artifact_export.build_docx)(request.title, request.content)
    except ValueError:
        raise HTTPException(422, "There is nothing in this text to put in a file") from None
    return Response(content=data, media_type=EXPORT_TYPES[request.kind],
                    headers={"Content-Disposition": f'attachment; filename="export.{request.kind}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
