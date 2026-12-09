"""Shared plumbing for calling Claude with the Claude SUBSCRIPTION login (Claude Agent SDK, the team_pulse flow), used by the RAG answer
model and the petition chat.

- Login: CLAUDE_CODE_OAUTH_TOKEN (made once with `claude setup-token`, kept in `.env`). ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are blanked
  for the child process, so a stray key can never silently switch billing.
- Claude gets NO tools (no files, shell or web), ignores every settings file and runs in an empty scratch folder: it only reads the prompt.
- Nothing sent or received is logged here. The caller decides what is sent; the owner approved sending client text to Claude (2026-11-21).
"""
import asyncio
import concurrent.futures
import os
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from app.core.accounts import effective_claude_token

MAX_TURNS = 4  # structured output may take a turn of its own; with no tools nothing else can happen
WEB_TOOLS = ("WebSearch", "WebFetch")  # the only tools any caller may enable, and only the general chat does
RunQuery = Callable[[str, Any], Awaitable[List[Any]]]


class ClaudeCallError(Exception):
    """Claude could not be reached or did not answer; `code` is safe to log (no text)."""

    def __init__(self, code: str, timeout: bool = False) -> None:
        super().__init__(code)
        self.code, self.timeout = code, timeout


async def sdk_query(prompt: str, options: Any) -> List[Any]:
    from claude_agent_sdk import query

    return [message async for message in query(prompt=prompt, options=options)]


def scratch_dir() -> str:
    path = Path(tempfile.gettempdir()) / "rag-claude-empty"
    path.mkdir(exist_ok=True)
    return str(path)


def subscription_options(model: str, system: str, effort: str, output_format: Optional[Dict[str, Any]] = None, tools: Sequence[str] = (),
                         max_turns: int = MAX_TURNS, mcp_servers: Optional[Dict[str, Any]] = None, mcp_tools: Sequence[str] = (), hooks: Optional[Dict[str, Any]] = None) -> Any:
    """No tools unless the caller names them; the built-in tools that can be enabled are only WebSearch / WebFetch, never Claude Code's own
    files or shell. The project agent (app/services/project_agent.py) adds its OWN tools through `mcp_servers`: they only relay a request to the
    user's desktop app, which asks the user and does the work there. `mcp_tools` names them (mcp__<server>__<tool>)."""
    from claude_agent_sdk import ClaudeAgentOptions

    allowed = [t for t in tools if t in WEB_TOOLS]

    env = {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}  # subscription only: never fall back to API billing
    token = effective_claude_token()  # the token the admin selected in the dashboard, else CLAUDE_CODE_OAUTH_TOKEN from .env
    if token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    extra = {"output_format": output_format} if output_format else {}
    extra.update({"mcp_servers": mcp_servers} if mcp_servers else {})
    extra.update({"hooks": hooks} if hooks else {})  # the project agent gates WebSearch / WebFetch with a hook that asks the user
    return ClaudeAgentOptions(model=model, system_prompt=system, tools=allowed, allowed_tools=allowed + list(mcp_tools), setting_sources=[],
                              permission_mode="dontAsk", max_turns=max_turns, cwd=scratch_dir(), env=env, effort=effort, **extra)


def run_sync(run_query: RunQuery, prompt: str, options: Any, timeout_s: float) -> List[Any]:
    """Runs the async query from synchronous code (a worker thread, or inside an event loop via a thread of its own)."""
    async def bounded() -> List[Any]:
        return await asyncio.wait_for(run_query(prompt, options), timeout_s)
    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(bounded())
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, bounded()).result()
    except (asyncio.TimeoutError, TimeoutError):
        raise ClaudeCallError("timeout", timeout=True) from None
    except ClaudeCallError:
        raise
    except Exception as error:  # noqa: BLE001 - CLI missing, process died, connection lost: only the type name is kept
        raise ClaudeCallError(f"claude_code_{type(error).__name__}") from None


def final_result(received: List[Any]) -> Any:
    """The SDK's result message; raises ClaudeCallError for a missing result or an error result (credentials, rate limit, ...)."""
    result = next((m for m in reversed(received) if hasattr(m, "is_error") and hasattr(m, "structured_output")), None)
    if result is None:
        raise ClaudeCallError("no_result")
    if result.is_error:
        status = int(getattr(result, "api_error_status", 0) or 0)
        code = {401: "claude_credentials", 403: "claude_credentials", 429: "claude_rate_limited"}.get(status)
        raise ClaudeCallError(code or f"claude_error_{status or getattr(result, 'subtype', 'unknown')}")
    return result


def token_ready() -> bool:
    return bool(effective_claude_token())
