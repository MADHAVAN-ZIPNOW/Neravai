"""Free conversation with Claude in the Lawyer AI chat: greetings, follow-ups, general and legal-knowledge questions, help with wording,
and (CHAT_WEB_SEARCH, on by default) web search for current information.

Claude sees the recent conversation (last turns only), so it replies to the moment instead of repeating itself. Facts about the user's
own client files come only from the document answers (the RAG route, with checked quotes), never from here. Web search is enabled ONLY
in this route (never for petitions or document answers), and Claude is told never to put client names or case facts into a search.
Nothing sent or received is logged.
"""
import os
from typing import Dict, List, Optional, Tuple

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options
from app.petition.services.claude_petition_client import current_model
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmError, PetitionLlmUnavailable
from app.services.web_sources import consulted_pages, number_citations

MAX_TURNS = 12
MAX_TURN_CHARS = 2000
TIMEOUT_S = 180.0
WEB_TURNS = 20
# Context only, no scripted behaviour: Claude decides how to talk and what to do.
SYSTEM = ("You are Claude, the assistant inside Lawyer AI, an app used by advocates in Tamil Nadu, India. Below is the recent "
          "conversation. The app separately answers questions about the user's own case files from their documents and drafts petitions.")
WEB_RULES = (" You can search and read the web. Keep client and party names out of search queries (they are confidential). "
             "For any question about law, a case, a judgment, a statute, a deadline, a person, a place or an event, search the web first and answer from what "
             "you read, with sources; skip the search only for greetings, thanks or help with wording. Write like a research assistant: begin with a direct answer in one or two sentences, then, if there is more to say, "
             "short sections with a bold heading or bullet points, never a wall of text. Cite every factual claim by putting the source link right after "
             "it as a markdown link, [short site name](full url), using only pages you actually read; the app turns these into numbered citations. "
             "Do not add a list of sources at the end.")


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


def reply_with_sources(message: str, history: List[Dict[str, str]], petition: Optional[str] = None, run_query: Optional[RunQuery] = None) -> Tuple[str, List[dict]]:
    """The answer, with its links turned into [n] markers, and the ordered list of pages behind them (empty when Claude did not search)."""
    web = web_search_enabled()
    model = current_model()
    options = subscription_options(model, SYSTEM + (WEB_RULES if web else ""), os.environ.get("PETITION_CLAUDE_EFFORT") or "medium",
                                   tools=("WebSearch", "WebFetch") if web else (), max_turns=WEB_TURNS if web else 2)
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
    return number_citations(text.strip(), consulted_pages(received))


def reply(message: str, history: List[Dict[str, str]], petition: Optional[str] = None, run_query: Optional[RunQuery] = None) -> str:
    """Just the answer text (links kept as [n] markers); callers that need the sources use reply_with_sources."""
    return reply_with_sources(message, history, petition, run_query)[0]
