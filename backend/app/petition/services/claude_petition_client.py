"""Claude as the model for the petition chat, the Template Builder and batch refinement (Claude is the only provider, docs/llm-policy.md).

A subclass of PetitionLlmClient that supplies the model call (`_chat`) and the readiness check (`status`); every caller keeps its own
prompts, JSON checks, retries and masking. The Template Builder still sends only masked, doubtful sentences (never the petition or raw client
details). Login is the Claude subscription (app/core/claude_subscription.py: API keys blanked, no tools).
The owner approved sending this text to Claude (2026-11-21). Nothing sent or received is logged.
"""
import json
import os
import re
from contextvars import ContextVar
from typing import Optional

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options, token_ready
from app.petition.core.ai_settings import LLM_TIMEOUT_SECONDS
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmClient, PetitionLlmError, PetitionLlmUnavailable

DEFAULT_MODEL = "claude-opus-5-5"
# The models the user can pick under the chat box (alias -> full model id). One choice covers every Claude call of that request.
CLAUDE_MODELS = {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}
chosen_alias: ContextVar[Optional[str]] = ContextVar("chosen_claude_model", default=None)


def use_model(alias: Optional[str], client: Optional[object] = None) -> None:
    """Applies the user's pick for the rest of this request (call it inside the endpoint, in the same thread as the work)."""
    chosen_alias.set(alias if alias in CLAUDE_MODELS else None)
    if client is not None and getattr(client, "is_claude", False) and alias in CLAUDE_MODELS:
        client.model = CLAUDE_MODELS[alias]  # type: ignore[attr-defined]


def current_model() -> str:
    """The user's pick for this request, else PETITION_CLAUDE_MODEL, else the default."""
    alias = chosen_alias.get()
    return CLAUDE_MODELS[alias] if alias in CLAUDE_MODELS else os.environ.get("PETITION_CLAUDE_MODEL") or DEFAULT_MODEL
JSON_RULE = ("Reply with exactly one JSON object and nothing else: no explanation, no markdown, no code fences. "
             "Follow the field names and the shape the request describes.")
TEXT_RULE = "Answer the request directly."
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def petition_provider() -> str:
    """Always "claude": it is the only petition model provider (kept so the callers that gate on it keep working)."""
    return "claude"


def first_json_object(reply: str) -> str:
    """The JSON object in Claude's reply (fences or a stray sentence around it removed); the caller's Pydantic check does the rest."""
    text = FENCE.sub("", reply.strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


class ClaudePetitionClient(PetitionLlmClient):
    is_claude = True  # reads every missing template field in one call (see template_fact_extractor)
    def __init__(self, model: Optional[str] = None, run_query: Optional[RunQuery] = None) -> None:
        super().__init__(model=model or current_model())
        self.run_query = run_query or sdk_query
        self.effort = os.environ.get("PETITION_CLAUDE_EFFORT") or "medium"

    def status(self) -> dict:
        """Used by the screen's model indicator and by the builder before it asks. Never raises."""
        if not token_ready():
            return {"reachable": False, "model": self.model, "model_ready": False,
                    "message": "Claude is not connected: CLAUDE_CODE_OAUTH_TOKEN is not set on the server."}
        return {"reachable": True, "model": self.model, "model_ready": True, "message": "ready"}

    def _chat(self, messages: list[dict], json_mode: bool) -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        system = (system + "\n\n" if system else "") + (JSON_RULE if json_mode else TEXT_RULE)
        turns = [m for m in messages if m["role"] != "system"]
        # one prompt: a retry carries the earlier reply and the correction request, labelled so Claude sees the exchange
        prompt = turns[0]["content"] if len(turns) == 1 else "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in turns)
        try:
            result = final_result(run_sync(self.run_query, prompt, subscription_options(self.model, system, self.effort),
                                           float(LLM_TIMEOUT_SECONDS)))
        except ClaudeCallError as error:
            if error.timeout:
                raise PetitionLlmError("Claude took too long to answer") from None
            if error.code in ("claude_credentials", "claude_code_CLINotFoundError"):
                raise PetitionLlmUnavailable("Claude is not connected. Check CLAUDE_CODE_OAUTH_TOKEN on the server.") from None
            raise PetitionLlmError(f"Claude did not answer ({error.code})") from None
        if getattr(result, "stop_reason", None) == "refusal":
            raise PetitionLlmBadResponse("Claude declined this request")
        reply = result.result if isinstance(result.result, str) else ""
        if not reply.strip():
            raise PetitionLlmBadResponse("Claude answered without any text")
        return first_json_object(reply) if json_mode else reply


def petition_llm() -> PetitionLlmClient:
    """The model client for the petition chat, the Template Builder and batch refinement: Claude."""
    return ClaudePetitionClient()


def is_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False
