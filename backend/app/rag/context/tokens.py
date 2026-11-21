"""Token counting with the real Gemma tokenizer (the tokenizer.json that ships with the model), never a character or word guess.

If the tokenizer files are missing the counter refuses to load (TokenizerUnavailable). There is no estimate to fall back on: a wrong count
would overflow the context window and silently cut the evidence, so the answer path fails closed instead.
"""
import threading
from pathlib import Path
from typing import Dict, Optional, Protocol

from tokenizers import Tokenizer

CHAT_TEMPLATE_OVERHEAD = 24  # turn markers and BOS that Ollama's Gemma template adds around the messages


class TokenizerUnavailable(RuntimeError):
    """The Gemma tokenizer files are not where RAG_TOKENIZER_PATH says."""


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...

    def truncate(self, text: str, max_tokens: int) -> str: ...


class GemmaTokenCounter:
    def __init__(self, tokenizer_dir: str) -> None:
        path = Path(tokenizer_dir) / "tokenizer.json"
        if not path.is_file():
            raise TokenizerUnavailable("the Gemma tokenizer.json was not found at the configured path")
        self._tokenizer = Tokenizer.from_file(str(path))

    def count(self, text: str) -> int:
        if not text:
            return 0
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def truncate(self, text: str, max_tokens: int) -> str:
        """The longest start of `text` that fits `max_tokens`, cut at a space where possible so no word is broken."""
        if max_tokens <= 0 or not text:
            return ""
        encoding = self._tokenizer.encode(text, add_special_tokens=False)
        if len(encoding.ids) <= max_tokens:
            return text
        end = encoding.offsets[max_tokens - 1][1]
        cut = text[:end]
        space = max(cut.rfind(" "), cut.rfind("\n"))
        return (cut[:space] if space > len(cut) // 2 else cut).rstrip()


_counters: Dict[str, GemmaTokenCounter] = {}
_lock = threading.Lock()


def gemma_counter(tokenizer_dir: str) -> GemmaTokenCounter:
    """One loaded tokenizer per path for the life of the process (loading it takes about a second)."""
    with _lock:
        if tokenizer_dir not in _counters:
            _counters[tokenizer_dir] = GemmaTokenCounter(tokenizer_dir)
        return _counters[tokenizer_dir]


def tokenizer_ready(tokenizer_dir: str) -> Optional[str]:
    """None when the tokenizer loads, else a short code (used by the start-up check and the metrics)."""
    try:
        gemma_counter(tokenizer_dir)
    except TokenizerUnavailable:
        return "tokenizer_missing"
    except Exception as error:  # noqa: BLE001
        return type(error).__name__
    return None
