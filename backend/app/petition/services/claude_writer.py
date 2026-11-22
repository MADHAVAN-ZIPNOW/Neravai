"""Claude writes the petition chat's replies and the petition's free-text sections (grounds, facts) when the petition features use
Claude (PETITION_LLM_PROVIDER=claude, subscription login). Every function returns None when Claude is off or fails, so the caller
keeps its rule-built text. Nothing sent or received is logged; only error codes are.
"""
import logging
import os
from typing import Any, Optional

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options, token_ready

log = logging.getLogger("app.claude_writer")
TIMEOUT_S = 120.0


def enabled() -> bool:
    from app.petition.services.claude_petition_client import petition_provider

    return petition_provider() == "claude" and token_ready()


def model() -> str:
    from app.petition.services.claude_petition_client import DEFAULT_MODEL

    return os.environ.get("PETITION_CLAUDE_MODEL") or DEFAULT_MODEL


def ask_text(system: str, prompt: str, run_query: Optional[RunQuery] = None, effort: str = "low") -> Optional[str]:
    """Claude's plain-text answer, or None."""
    if run_query is None and not enabled():
        return None
    try:
        result = final_result(run_sync(run_query or sdk_query, prompt, subscription_options(model(), system, effort, max_turns=2), TIMEOUT_S))
    except ClaudeCallError as error:
        log.warning("claude_writer text failed code=%s", error.code)
        return None
    text = result.result if isinstance(result.result, str) else ""
    return text.strip() or None


def ask_json(system: str, prompt: str, schema: dict, run_query: Optional[RunQuery] = None, effort: str = "medium",
             timeout_s: float = TIMEOUT_S) -> Optional[Any]:
    """Claude's structured answer (validated by the SDK against `schema`), or None."""
    if run_query is None and not enabled():
        return None
    options = subscription_options(model(), system, effort, output_format={"type": "json_schema", "schema": schema}, max_turns=4)
    try:
        result = final_result(run_sync(run_query or sdk_query, prompt, options, timeout_s))
    except ClaudeCallError as error:
        log.warning("claude_writer json failed code=%s", error.code)
        return None
    return result.structured_output
