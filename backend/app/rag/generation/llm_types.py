"""The answer-model interface shared by the Claude clients: reply type, client protocol and error codes.

Claude is the only model provider (docs/llm-policy.md). Nothing sent or received is ever logged: both can hold client text. Errors carry a code and no text.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Protocol


class LlmError(Exception):
    """Any problem getting a reply from the model."""


class LlmUnavailable(LlmError):
    """The model service is not reachable or not connected."""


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
    load_ms: float = 0.0  # always 0 for Claude; kept so metrics and traces keep their shape


class LlmClient(Protocol):
    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply: ...
