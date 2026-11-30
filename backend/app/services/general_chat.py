"""Free conversation with Claude in the Lawyer AI chat: greetings, follow-ups, general and legal-knowledge questions, help with wording,
and (CHAT_WEB_SEARCH, on by default) web search for current information.

Claude sees the recent conversation (last turns only), so it replies to the moment instead of repeating itself. Facts about the user's
own client files come only from the document answers (the RAG route, with checked quotes), never from here. Web search is enabled ONLY
in this route (never for petitions or document answers), and Claude is told never to put client names or case facts into a search.
Nothing sent or received is logged.
"""
import os
from typing import Dict, List, Optional, Tuple

from app.core.claude_subscription import WEB_TOOLS, ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options
from app.petition.services.claude_petition_client import current_model
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmError, PetitionLlmUnavailable

MAX_TURNS = 12
MAX_TURN_CHARS = 2000
TIMEOUT_S = 180.0
WEB_TURNS = 20
VOICE_WEB_TURNS = 6
VOICE_RULES = (" The answer is read aloud: reply in two to four short plain sentences, no lists, no markdown. "
               "Reply in the language the user spoke: Tamil script for Tamil, English for English.")
# Context only, no scripted behaviour: Claude decides how to talk and what to do.
SYSTEM = ("You are Claude, the assistant inside Lawyer AI, an app used by advocates in Tamil Nadu, India. Below is the recent "
          "conversation. The app separately answers questions about the user's own case files from their documents and drafts petitions.")
WEB_RULES = (" You can search and read the web. Keep client and party names out of search queries (they are confidential); "
             "cite the pages you used.")


def web_search_enabled() -> bool:
    return (os.environ.get("CHAT_WEB_SEARCH") or "true").strip().lower() not in ("0", "false", "no", "off")


def transcript(history: List[Dict[str, str]], message: str, petition: Optional[str]) -> str:
    """The prompt: a note about the petition in progress (if any), the recent turns, then the new message."""
    lines = [f"[Petition in progress: {petition}]"] if petition else []
    for turn in history[-MAX_TURNS:]:
        speaker = "User" if turn.get("role") == "user" else "Assistant"
        lines.append(f"{speaker}: {str(turn.get('content', ''))[:MAX_TURN_CHARS]}")
    lines.append(f"User: {message}")
    lines.append("Assistant:")
    return "\n\n".join(lines)


def used_web(received: list) -> bool:
    """True when Claude actually called WebSearch or WebFetch for this reply (not merely was allowed to)."""
    for message in received:
        content = getattr(message, "content", None)
        if isinstance(content, list) and any(getattr(block, "name", None) in WEB_TOOLS for block in content):
            return True
    return False


def reply_with_source(message: str, history: List[Dict[str, str]], petition: Optional[str] = None,
                      run_query: Optional[RunQuery] = None, fast: bool = False) -> Tuple[str, str]:
    """(reply text, source): "web" when Claude searched or read the web for it, otherwise "model" (Claude's own knowledge).
    Answers from the user's documents never come from here; they are the RAG route.
    fast (voice): a short spoken-style answer, low effort and fewer web steps, so the voice starts sooner."""
    web = web_search_enabled() and not fast  # voice: no web steps, they cost seconds; the answer comes from Claude's own knowledge
    model = current_model()
    effort = "low" if fast else (os.environ.get("PETITION_CLAUDE_EFFORT") or "medium")
    system = SYSTEM + (WEB_RULES if web else "") + (VOICE_RULES if fast else "")
    options = subscription_options(model, system, effort, tools=("WebSearch", "WebFetch") if web else (),
                                   max_turns=(VOICE_WEB_TURNS if fast else WEB_TURNS) if web else 2)
    try:
        received = run_sync(run_query or sdk_query, transcript(history, message, petition), options, TIMEOUT_S)
        result = final_result(received)
    except ClaudeCallError as error:
        if error.code == "claude_credentials":
            raise PetitionLlmUnavailable("Claude is not connected. Check CLAUDE_CODE_OAUTH_TOKEN on the server.") from None
        raise PetitionLlmError("Claude took too long to answer" if error.timeout else f"Claude did not answer ({error.code})") from None
    text = result.result if isinstance(result.result, str) else ""
    if getattr(result, "stop_reason", None) == "refusal" or not text.strip():
        raise PetitionLlmBadResponse("Claude did not give an answer to that")
    return text.strip(), "web" if web and used_web(received) else "model"


def reply(message: str, history: List[Dict[str, str]], petition: Optional[str] = None, run_query: Optional[RunQuery] = None) -> str:
    return reply_with_source(message, history, petition, run_query)[0]
