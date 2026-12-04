"""POST /api/chat/followups: three short follow-up questions the user might ask next, shown under an answer like Perplexity's "Related".

Fast model, no tools, no web. The question and answer are sent to Claude exactly as the chat already does; nothing is logged. This never blocks the
screen: any failure answers with an empty list and the app simply shows no suggestions.
"""
import json
import logging
import re
from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.core.claude_subscription import ClaudeCallError, final_result, run_sync, sdk_query, subscription_options

log = logging.getLogger("followups")
router = APIRouter(prefix="/api/chat", tags=["chat"])

MODEL = "claude-haiku-5-5"
TIMEOUT_S = 45.0
COUNT = 3
MAX_QUESTION_CHARS = 2000
MAX_ANSWER_CHARS = 3000
MAX_SUGGESTION_CHARS = 120
SYSTEM = (
    "You suggest follow-up questions for a legal assistant used by advocates in Tamil Nadu, India. Given the user's question and the assistant's answer, "
    f"write exactly {COUNT} short follow-up questions the user is likely to ask next. Each is a question of at most 12 words, specific to the answer, "
    "and different from the others. Write them in the same language as the user's question (Tamil if the question is in Tamil). "
    "Do not repeat the original question. Never include names of clients or parties. "
    "Reply with ONLY a JSON array of strings, nothing else."
)


class FollowUpRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    answer: str = Field(..., min_length=1, max_length=MAX_ANSWER_CHARS)


class FollowUpResponse(BaseModel):
    items: List[str]


def parse(text: str) -> List[str]:
    """The suggestions from Claude's reply: a JSON array, or failing that one question per line."""
    found = re.search(r"\[.*\]", text, re.S)
    if found:
        try:
            data = json.loads(found.group(0))
            if isinstance(data, list):
                return [str(x).strip() for x in data if str(x).strip()]
        except ValueError:
            pass
    return [re.sub(r"^[\s\-\*\d\.\)]+", "", line).strip() for line in text.splitlines() if "?" in line or "?" in line]


@router.post("/followups", response_model=FollowUpResponse, summary="Suggest follow-up questions",
    description=(
        "Returns up to three short follow-up questions for a question and its answer. Any signed-in user; if Claude fails the answer is an empty list rather than an error."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "Invalid request body."}})
def followups(request: FollowUpRequest, _user: dict = Depends(current_user)) -> FollowUpResponse:
    options = subscription_options(MODEL, SYSTEM, "low", tools=(), max_turns=2)
    prompt = f"User's question:\n{request.question}\n\nAssistant's answer:\n{request.answer}\n\nThe {COUNT} follow-up questions as a JSON array:"
    try:
        result = final_result(run_sync(sdk_query, prompt, options, TIMEOUT_S))
        text = result.result if isinstance(result.result, str) else ""
    except ClaudeCallError as error:
        log.info("followups unavailable code=%s", error.code)
        return FollowUpResponse(items=[])
    except Exception as error:  # noqa: BLE001 - suggestions are optional
        log.info("followups failed error=%s", type(error).__name__)
        return FollowUpResponse(items=[])
    seen, items = set(), []
    for suggestion in parse(text):
        suggestion = suggestion[:MAX_SUGGESTION_CHARS]
        key = suggestion.lower()
        if suggestion and key not in seen and key != request.question.strip().lower():
            seen.add(key)
            items.append(suggestion)
    return FollowUpResponse(items=items[:COUNT])
