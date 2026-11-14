"""Client for the local Ollama server. Only local models are used; no text leaves this machine.

Nothing here logs the text sent to the model or the text it returns: both can hold client details."""
import json
import logging
import urllib.error
import urllib.request
from typing import Callable, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.petition.core.ai_settings import (OLLAMA_KEEP_ALIVE, OLLAMA_NUM_CTX, OLLAMA_NUM_PREDICT, OLLAMA_TIMEOUT_SECONDS,
                                  ollama_base_url, ollama_model)
from app.petition.schemas.case_facts_schema import ExtractedFacts
from app.petition.services.ollama_prompt import EXTRACTION_PROMPT, known_facts_text

log = logging.getLogger("app.ollama")
Transport = Callable[[str, str, Optional[bytes], float], bytes]
T = TypeVar("T", bound=BaseModel)



class OllamaError(Exception):
    """Any problem talking to the local model."""


class OllamaUnavailable(OllamaError):
    """Ollama is not running, or the model is not installed."""


class OllamaBadResponse(OllamaError):
    """The model answered, but not with usable JSON after one retry."""


def _http(method: str, url: str, body: Optional[bytes], timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - local URL from settings
        return response.read()


def _error_summary(error: Exception) -> str:
    """Where the problem is, never the submitted value (which may be client data)."""
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors(
            include_url=False, include_context=False, include_input=False))[:600]
    return f"{type(error).__name__}: the answer was not valid JSON"


class OllamaClient:
    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None,
                 timeout: float = OLLAMA_TIMEOUT_SECONDS, transport: Transport = _http) -> None:
        self.base_url = (base_url or ollama_base_url()).rstrip("/")
        self.model = model or ollama_model()
        self.timeout, self.transport = timeout, transport

    def _call(self, method: str, path: str, payload: Optional[dict] = None) -> dict:
        """One retry on a temporary connection failure; a clear error if Ollama is not running."""
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        last: Optional[Exception] = None
        for attempt in (1, 2):
            try:
                return json.loads(self.transport(method, self.base_url + path, body, self.timeout))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise OllamaUnavailable(f"Model '{self.model}' is not installed. Run: ollama pull {self.model}") from exc
                raise OllamaError(f"Ollama returned HTTP {exc.code}") from exc
            except TimeoutError as exc:  # the model is thinking too long: do not wait the full time again
                raise OllamaError("The local model took too long to answer") from exc
            except (urllib.error.URLError, ConnectionError, OSError) as exc:
                last = exc
                log.warning("ollama connection failed (attempt %s): %s", attempt, type(exc).__name__)
            except json.JSONDecodeError as exc:
                raise OllamaError("Ollama sent a reply that is not JSON") from exc
        raise OllamaUnavailable(f"Ollama is not running at {self.base_url}. Start Ollama and try again.") from last

    def status(self) -> dict:
        """Used by the screen's model indicator. Never raises."""
        try:
            tags = self._call("GET", "/api/tags")
        except OllamaError as exc:
            return {"reachable": False, "model": self.model, "model_ready": False, "message": str(exc)}
        names = {m.get("name") for m in tags.get("models", [])} | {m.get("model") for m in tags.get("models", [])}
        ready = self.model in names or f"{self.model}:latest" in names
        message = "ready" if ready else f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"
        return {"reachable": True, "model": self.model, "model_ready": ready, "message": message}

    def _chat(self, messages: list[dict], json_mode: bool) -> str:
        payload: dict = {"model": self.model, "messages": messages, "stream": False, "keep_alive": OLLAMA_KEEP_ALIVE,
                         "options": {"temperature": 0, "num_ctx": OLLAMA_NUM_CTX, "num_predict": OLLAMA_NUM_PREDICT}}
        if json_mode:
            payload["format"] = "json"
        content = self._call("POST", "/api/chat", payload).get("message", {}).get("content")
        if not isinstance(content, str):
            raise OllamaBadResponse("Ollama answered without any text")
        return content

    def ask_json(self, prompt: str, schema: Type[T]) -> T:
        """One small question with a fixed JSON answer shape, checked with Pydantic; one retry that names the problem.
        Used by the template builder for single yes/no style decisions. The prompt and answer are never logged."""
        messages = [{"role": "user", "content": prompt}]
        reply = self._chat(messages, json_mode=True)
        try:
            return schema.model_validate_json(reply)
        except (ValidationError, ValueError) as first:
            summary = _error_summary(first)
        messages += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": f"That JSON was invalid ({summary}). Return corrected JSON only."}]
        retry = self._chat(messages, json_mode=True)
        try:
            return schema.model_validate_json(retry)
        except (ValidationError, ValueError) as second:
            log.error("ask_json failed after retry: reply_chars=%s problem=%s", len(retry), _error_summary(second))
            raise OllamaBadResponse("The model did not return a usable answer.") from second

    def extract_case_facts(self, user_text: str, existing_case_facts: dict) -> ExtractedFacts:
        """Structured JSON (format=json), checked with Pydantic; one retry that includes the validation error."""
        existing = known_facts_text(existing_case_facts)
        prompt = EXTRACTION_PROMPT.replace("{{existing_case_facts}}", existing).replace("{{user_text}}", user_text)
        messages = [{"role": "user", "content": prompt}]
        reply = self._chat(messages, json_mode=True)
        try:
            return ExtractedFacts.model_validate_json(reply)
        except (ValidationError, ValueError) as first:
            summary = _error_summary(first)
        messages += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": f"That JSON was invalid ({summary}). Return corrected JSON only, "
                                                 "in the same schema."}]
        retry = self._chat(messages, json_mode=True)
        try:
            return ExtractedFacts.model_validate_json(retry)
        except (ValidationError, ValueError) as second:
            # The raw answer is not logged: it can hold client details. Only its size and the problem are.
            log.error("extraction failed after retry: reply_chars=%s problem=%s", len(retry), _error_summary(second))
            raise OllamaBadResponse("The model did not return usable facts. Please rephrase and try again.") from second
