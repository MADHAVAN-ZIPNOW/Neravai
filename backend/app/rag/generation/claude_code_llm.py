"""Claude through the Claude Agent SDK with a Claude SUBSCRIPTION login (the team_pulse flow), chosen with RAG_LLM_PROVIDER=claude.

Authentication: the SDK starts the Claude Code CLI bundled in the `claude-agent-sdk` wheel, which signs in with CLAUDE_CODE_OAUTH_TOKEN (made
once with `claude setup-token`, kept in `.env`). ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are blanked for the child process, so a stray key
can never silently switch billing.

THIS SENDS THE QUESTION AND THE EVIDENCE PASSAGES (client document text) TO ANTHROPIC. The owner chose this (2026-11-21). Claude gets NO
tools (no files, no shell, no web), ignores every settings file, and runs in an empty scratch folder. Its reply is structured JSON (the same
answer schema Gemma gets) and goes through every A3 check. Nothing sent or received is logged; errors carry a code only.
"""
import asyncio
import concurrent.futures
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from app.rag.generation.claude_llm import claude_schema, split_system
from app.rag.generation.ollama_llm import LlmBadReply, LlmError, LlmReply, LlmTimeout, LlmUnavailable
from app.rag.settings import RagSettings

MAX_TURNS = 4  # structured output may take a turn of its own; no tools exist, so nothing else can happen
RunQuery = Callable[[str, Any], Awaitable[List[Any]]]


async def sdk_query(prompt: str, options: Any) -> List[Any]:
    from claude_agent_sdk import query

    return [message async for message in query(prompt=prompt, options=options)]


def scratch_dir() -> str:
    path = Path(tempfile.gettempdir()) / "rag-claude-empty"
    path.mkdir(exist_ok=True)
    return str(path)


class ClaudeCodeLlm:
    def __init__(self, settings: RagSettings, run_query: Optional[RunQuery] = None, clock: Callable[[], float] = time.perf_counter) -> None:
        self.settings, self.clock = settings, clock
        self.model = settings.claude_model
        self.run_query = run_query or sdk_query

    def options(self, system: str, schema: Dict[str, Any]) -> Any:
        from claude_agent_sdk import ClaudeAgentOptions

        env = {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}  # subscription only: never fall back to API billing
        token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
        if token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = token
        return ClaudeAgentOptions(model=self.settings.claude_model, system_prompt=system, tools=[], allowed_tools=[], setting_sources=[],
                                  permission_mode="dontAsk", max_turns=MAX_TURNS, cwd=scratch_dir(), env=env, effort=self.settings.claude_effort,
                                  output_format={"type": "json_schema", "schema": claude_schema(schema)})

    def chat(self, messages: List[Dict[str, str]], schema: Dict[str, Any]) -> LlmReply:
        system, turns = split_system(messages)
        prompt = "\n\n".join(t["content"] for t in turns)
        started = self.clock()
        received = self._run(prompt, self.options(system, schema))
        return self._parse(received, (self.clock() - started) * 1000)

    def _run(self, prompt: str, options: Any) -> List[Any]:
        timeout = float(self.settings.llm_timeout_s)

        async def bounded() -> List[Any]:
            return await asyncio.wait_for(self.run_query(prompt, options), timeout)
        try:
            try:
                asyncio.get_running_loop()
            except RuntimeError:  # the usual case: the answer path runs in a worker thread with no event loop
                return asyncio.run(bounded())
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:  # called from inside a loop: run in a thread of its own
                return pool.submit(asyncio.run, bounded()).result()
        except (asyncio.TimeoutError, TimeoutError):
            raise LlmTimeout("timeout") from None
        except LlmError:
            raise
        except Exception as error:  # noqa: BLE001 - CLI missing, process died, connection lost: only the type name is kept
            raise LlmUnavailable(f"claude_code_{type(error).__name__}") from None

    def _parse(self, received: List[Any], latency_ms: float) -> LlmReply:
        result = next((m for m in reversed(received) if hasattr(m, "is_error") and hasattr(m, "structured_output")), None)
        if result is None:
            raise LlmBadReply("no_result")
        if result.is_error:
            status = int(getattr(result, "api_error_status", 0) or 0)
            if status in (401, 403):
                raise LlmUnavailable("claude_credentials")
            if status == 429:
                raise LlmUnavailable("claude_rate_limited")
            raise LlmUnavailable(f"claude_error_{status or getattr(result, 'subtype', 'unknown')}")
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
        return LlmReply(text=json.dumps(data, ensure_ascii=False), model=self.settings.claude_model,
                        prompt_tokens=int(usage.get("input_tokens", 0) or 0), output_tokens=int(usage.get("output_tokens", 0) or 0),
                        latency_ms=latency_ms)
