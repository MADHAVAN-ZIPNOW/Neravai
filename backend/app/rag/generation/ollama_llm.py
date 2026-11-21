"""Gemma 3 4B-it (Q4_K_M) through the local Ollama server, with structured JSON output (`format` = a JSON schema).

Only the local machine is contacted. Temperature 0 and a fixed seed make the same prompt give the same reply. Neither the messages sent
nor the reply received is ever logged: both can hold client text. Errors carry a code and no text.
"""
import json
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Protocol

from app.rag.settings import RagSettings

DEFAULT_BASE_URL = "http://localhost:11434"
KEEP_ALIVE = "30m"  # a cold model load takes about 40 seconds: keep it in memory between questions
Transport = Callable[[str, str, Optional[bytes], float], bytes]


class LlmError(Exception):
    """Any problem getting a reply from the model."""


class LlmUnavailable(LlmError):
    """Ollama is not running, or the model is not installed."""


class LlmTimeout(LlmError):
    """The model took longer than RAG_LLM_TIMEOUT_S."""


class LlmBadReply(LlmError):
    """The model answered, but not with a complete reply (for example it ran out of room)."""


@dataclass(frozen=True)
class LlmReply:
    text: str
    model: str
    prompt_tokens: int
    output_tokens: int
    latency_ms: float
    load_ms: float = 0.0  # Ollama load_duration: large when the model was not in memory (a cold start)


class LlmClient(Protocol):
    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply: ...


def _http(method: str, url: str, body: Optional[bytes], timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - the URL comes from settings, not from a user
        return response.read()


class OllamaLlm:
    def __init__(self, settings: RagSettings, transport: Transport = _http, clock: Callable[[], float] = time.perf_counter) -> None:
        self.settings, self.transport, self.clock = settings, transport, clock
        self.base_url = (settings.llm_base_url or os.environ.get("OLLAMA_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")

    def payload(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> Dict[str, Any]:
        s = self.settings
        return {"model": s.llm_model, "messages": messages, "stream": False, "format": schema, "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0, "seed": s.llm_seed, "num_ctx": s.llm_num_ctx, "num_predict": s.llm_max_output_tokens}}

    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply:
        body = json.dumps(self.payload(messages, schema)).encode("utf-8")
        started = self.clock()
        try:
            raw = self.transport("POST", self.base_url + "/api/chat", body, float(self.settings.llm_timeout_s))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise LlmUnavailable("model_not_installed") from None
            raise LlmError(f"http_{error.code}") from None
        except (socket.timeout, TimeoutError):
            raise LlmTimeout("timeout") from None
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            reason = getattr(error, "reason", None)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise LlmTimeout("timeout") from None
            raise LlmUnavailable("ollama_unreachable") from None
        return self._parse(raw, (self.clock() - started) * 1000)

    def _parse(self, raw: bytes, latency_ms: float) -> LlmReply:
        try:
            data = json.loads(raw)
            text = data["message"]["content"]
        except (ValueError, KeyError, TypeError):
            raise LlmBadReply("not_json") from None
        if not isinstance(text, str) or not text.strip():
            raise LlmBadReply("empty_reply")
        if data.get("done_reason") == "length":
            raise LlmBadReply("truncated")  # the reply hit the output limit: a cut-off JSON cannot be trusted
        return LlmReply(text=text, model=str(data.get("model") or self.settings.llm_model), prompt_tokens=int(data.get("prompt_eval_count") or 0),
                        output_tokens=int(data.get("eval_count") or 0), latency_ms=latency_ms,
                        load_ms=_ns_to_ms(data.get("load_duration")))


def _ns_to_ms(value: Any) -> float:
    """Ollama reports durations in nanoseconds; anything unreadable counts as 0 (it is only used for metrics)."""
    try:
        return max(0.0, float(value or 0) / 1e6)
    except (TypeError, ValueError):
        return 0.0
