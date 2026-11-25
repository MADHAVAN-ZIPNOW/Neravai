"""Claude through the Claude Agent SDK with a Claude SUBSCRIPTION login (the team_pulse flow), chosen with RAG_LLM_PROVIDER=claude.

The login, the blanked API keys, the no-tools sandbox and the sync runner are shared with the petition chat (app/core/claude_subscription.py).
THIS SENDS THE QUESTION AND THE EVIDENCE PASSAGES (client document text) TO ANTHROPIC; the owner chose this (2026-11-21). The reply is
structured JSON (the same answer schema as the API client) and goes through every A3 check. Nothing sent or received is logged; errors carry a code.
"""
import json
import time
from typing import Any, Callable, Dict, List, Optional

from app.core.claude_subscription import MAX_TURNS, ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options
from app.rag.generation.claude_llm import claude_schema, split_system
from app.rag.generation.llm_types import LlmBadReply, LlmReply, LlmTimeout, LlmUnavailable
from app.rag.settings import RagSettings

__all__ = ["ClaudeCodeLlm", "MAX_TURNS"]


class ClaudeCodeLlm:
    def __init__(self, settings: RagSettings, run_query: Optional[RunQuery] = None, clock: Callable[[], float] = time.perf_counter) -> None:
        self.settings, self.clock = settings, clock
        self.model = settings.claude_model
        self.run_query = run_query or sdk_query

    def options(self, system: str, schema: Dict[str, Any]) -> Any:
        return subscription_options(self.settings.claude_model, system, self.settings.claude_effort,
                                    {"type": "json_schema", "schema": claude_schema(schema)})

    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply:
        system, turns = split_system(messages)
        prompt = "\n\n".join(t["content"] for t in turns)
        started = self.clock()
        try:
            received = run_sync(self.run_query, prompt, self.options(system, schema), float(self.settings.llm_timeout_s))
            result = final_result(received)
        except ClaudeCallError as error:
            if error.timeout:
                raise LlmTimeout("timeout") from None
            if error.code == "no_result":
                raise LlmBadReply("no_result") from None
            raise LlmUnavailable(error.code) from None
        return self._parse(result, (self.clock() - started) * 1000)

    def _parse(self, result: Any, latency_ms: float) -> LlmReply:
        if getattr(result, "stop_reason", None) == "refusal":
            raise LlmBadReply("refused")
        if getattr(result, "stop_reason", None) == "max_tokens":
            raise LlmBadReply("truncated")
        data = result.structured_output
        if data is None:  # fall back to the final text, which must then be the JSON itself
            try:
                data = json.loads(result.result or "")
            except ValueError:
                raise LlmBadReply("not_json") from None
        if not isinstance(data, dict):
            raise LlmBadReply("not_json")
        usage = getattr(result, "usage", None) or {}
        # Claude Code caches most of the prompt: the real prompt size is uncached + cache-read + cache-written input tokens
        prompt = sum(int(usage.get(k, 0) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        return LlmReply(text=json.dumps(data, ensure_ascii=False), model=self.settings.claude_model, prompt_tokens=prompt,
                        output_tokens=int(usage.get("output_tokens", 0) or 0), latency_ms=latency_ms)
