"""Claude in place of the local Qwen model for the petition chat, the Template Builder and batch refinement (PETITION_LLM_PROVIDER=claude).

A drop-in subclass of OllamaClient: only the model call (`_chat`) and the readiness check (`status`) change, so every caller keeps its own
prompts, JSON checks, retries and masking. The Template Builder still sends only masked, doubtful sentences (never the petition or raw client
details), exactly as it did to Qwen. Login is the Claude subscription (app/core/claude_subscription.py: API keys blanked, no tools).
The owner approved sending this text to Claude (2026-11-21). Nothing sent or received is logged.
"""
import json
import os
import re
from typing import Optional

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options, token_ready
from app.petition.core.ai_settings import OLLAMA_TIMEOUT_SECONDS
from app.petition.services.ollama_client import OllamaBadResponse, OllamaClient, OllamaError, OllamaUnavailable

DEFAULT_MODEL = "claude-opus-5-5"
JSON_RULE = ("Reply with exactly one JSON object and nothing else: no explanation, no markdown, no code fences. "
             "Follow the field names and the shape the request describes.")
TEXT_RULE = "Answer the request directly."
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def petition_provider() -> str:
    return (os.environ.get("PETITION_LLM_PROVIDER") or "ollama").strip().lower()


def first_json_object(reply: str) -> str:
    """The JSON object in Claude's reply (fences or a stray sentence around it removed); the caller's Pydantic check does the rest."""
    text = FENCE.sub("", reply.strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


class ClaudePetitionClient(OllamaClient):
    is_claude = True  # reads every missing template field in one call (see template_fact_extractor)
    def __init__(self, model: Optional[str] = None, run_query: Optional[RunQuery] = None) -> None:
        super().__init__(model=model or os.environ.get("PETITION_CLAUDE_MODEL") or DEFAULT_MODEL)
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
                                           float(OLLAMA_TIMEOUT_SECONDS)))
        except ClaudeCallError as error:
            if error.timeout:
                raise OllamaError("Claude took too long to answer") from None
            if error.code in ("claude_credentials", "claude_code_CLINotFoundError"):
                raise OllamaUnavailable("Claude is not connected. Check CLAUDE_CODE_OAUTH_TOKEN on the server.") from None
            raise OllamaError(f"Claude did not answer ({error.code})") from None
        if getattr(result, "stop_reason", None) == "refusal":
            raise OllamaBadResponse("Claude declined this request")
        reply = result.result if isinstance(result.result, str) else ""
        if not reply.strip():
            raise OllamaBadResponse("Claude answered without any text")
        return first_json_object(reply) if json_mode else reply


def petition_llm() -> OllamaClient:
    """The model client for the petition chat, the Template Builder and batch refinement: Claude or the local Qwen."""
    if petition_provider() == "claude":
        return ClaudePetitionClient()
    return OllamaClient()


def is_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False
