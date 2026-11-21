"""Claude (Anthropic API) as the answer model, chosen with RAG_LLM_PROVIDER=claude. Same interface and error codes as OllamaLlm, so every A3
check (exact quotes, citations, grounding, refusals, the confidence ceiling) still decides what reaches the user.

THIS SENDS THE QUESTION AND THE EVIDENCE PASSAGES (client document text) TO ANTHROPIC'S SERVERS. It is off by default; switching it on is
the owner's decision. Credentials come from the environment (ANTHROPIC_API_KEY, or ANTHROPIC_AUTH_TOKEN), never from code or logs.
Neither the messages nor the reply is ever logged. Errors carry a code and no text.

The reply shape is enforced with structured outputs (output_config.format = the same JSON schema Gemma gets, minus the length limits the
API does not take; the code-side checks enforce content). A safety refusal or a cut-off reply is a bad reply, never an answer.
"""
import json
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.rag.generation.ollama_llm import LlmBadReply, LlmError, LlmReply, LlmTimeout, LlmUnavailable
from app.rag.settings import RagSettings

FALLBACK_BETA = "server-side-fallback-2026-07-01"  # on a safety decline the API re-runs the request on a suitable model
UNSUPPORTED_KEYWORDS = ("minLength", "maxLength", "maxItems")


def claude_schema(schema: Any) -> Any:
    """The answer schema without the length keywords structured outputs does not accept (enums, required fields and
    additionalProperties stay: they are what guards the shape)."""
    if isinstance(schema, dict):
        return {k: claude_schema(v) for k, v in schema.items() if k not in UNSUPPORTED_KEYWORDS}
    if isinstance(schema, list):
        return [claude_schema(v) for v in schema]
    return schema


def split_system(messages: List[Dict[str, str]]) -> Tuple[str, List[Dict[str, str]]]:
    """Ollama-style messages (system first) -> the API's top-level system prompt and the user/assistant turns."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    return system, [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]


class ClaudeLlm:
    def __init__(self, settings: RagSettings, client: Optional[Any] = None, clock: Callable[[], float] = time.perf_counter) -> None:
        self.settings, self.clock = settings, clock
        self.model = settings.claude_model
        if client is None:
            import anthropic  # imported here: the package is only needed when Claude is the provider

            client = anthropic.Anthropic(timeout=float(settings.llm_timeout_s), max_retries=2)
        self.client = client

    def request(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> Dict[str, Any]:
        system, turns = split_system(messages)
        return {"model": self.settings.claude_model, "max_tokens": self.settings.claude_max_tokens, "system": system, "messages": turns,
                "output_config": {"effort": self.settings.claude_effort, "format": {"type": "json_schema", "schema": claude_schema(schema)}},
                "betas": [FALLBACK_BETA], "fallbacks": "default"}

    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply:
        started = self.clock()
        response = self._call(self.request(messages, schema))
        latency = (self.clock() - started) * 1000
        if response.stop_reason == "refusal":
            raise LlmBadReply("refused")
        if response.stop_reason == "max_tokens":
            raise LlmBadReply("truncated")  # a cut-off JSON cannot be trusted
        text = next((block.text for block in response.content if getattr(block, "type", "") == "text"), "")
        if not text.strip():
            raise LlmBadReply("empty_reply")
        try:
            json.loads(text)
        except ValueError:
            raise LlmBadReply("not_json") from None
        usage = response.usage
        return LlmReply(text=text, model=str(getattr(response, "model", None) or self.settings.claude_model),
                        prompt_tokens=int(getattr(usage, "input_tokens", 0) or 0), output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
                        latency_ms=latency)

    def _call(self, request: Dict[str, Any]) -> Any:
        import anthropic

        try:
            return self.client.beta.messages.create(**request)
        except anthropic.APITimeoutError:  # a subclass of APIConnectionError: must come first
            raise LlmTimeout("timeout") from None
        except anthropic.APIConnectionError:
            raise LlmUnavailable("claude_unreachable") from None
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise LlmUnavailable("claude_credentials") from None
        except anthropic.RateLimitError:
            raise LlmUnavailable("claude_rate_limited") from None
        except anthropic.APIStatusError as error:
            if error.status_code >= 500:
                raise LlmUnavailable(f"claude_http_{error.status_code}") from None
            raise LlmError(f"claude_http_{error.status_code}") from None
