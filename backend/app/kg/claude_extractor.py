"""Claude as the KG extractor (initial small samples). Uses the same Claude SUBSCRIPTION login as the rest of the app (CLAUDE_CODE_OAUTH_TOKEN in
.env, see app/core/claude_subscription.py): no tools, no files, no web, a strict JSON schema.

THIS SENDS MASKED CHUNK TEXT TO ANTHROPIC. The owner approved Claude for the initial KG sample. Identifiers (Aadhaar, PAN, phone, e-mail, long
numbers) are masked first (privacy.py); the extraction schema has no person type. Nothing sent or received is ever logged: only codes."""
import os
import time
from typing import Any, Callable, Optional

from app.core.claude_subscription import ClaudeCallError, final_result, run_sync, sdk_query, subscription_options, token_ready
from app.kg import extraction_schema as contract
from app.kg.prompts import prompts

DEFAULT_MODEL = "claude-sonnet-5-5"
RETRY_WAITS_S = (0, 8, 25)
TRANSIENT = ("timeout", "claude_rate_limited", "no_result", "no_structured_output")


def is_transient(code: str) -> bool:
    """Worth another try: a timeout, a rate limit, a missing result or a server-side (5xx) error. Logins and other client errors are not."""
    return code in TRANSIENT or code.startswith("claude_error_5")


class ExtractionFailed(Exception):
    """Claude could not produce an extraction for this chunk. `code` is safe to log (no text)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ClaudeExtractor:
    def __init__(self, model: Optional[str] = None, run_query: Optional[Callable] = None, effort: Optional[str] = None,
                 timeout_s: Optional[float] = None, sleep: Callable[[float], None] = time.sleep) -> None:
        self.model = model or os.environ.get("KG_CLAUDE_MODEL") or DEFAULT_MODEL
        self.effort = effort or os.environ.get("KG_CLAUDE_EFFORT") or "medium"
        self.timeout_s = timeout_s or float(os.environ.get("KG_CLAUDE_TIMEOUT") or 300)
        self.run_query, self.sleep = run_query, sleep

    @property
    def version(self) -> str:
        """Recorded on every node and edge: which model, prompt and schema produced it."""
        return f"claude:{self.model}/{contract.PROMPT_VERSION}/s{contract.SCHEMA_VERSION}"

    def ready(self) -> bool:
        return self.run_query is not None or token_ready()

    def extract(self, masked_text: str, language: str) -> Any:
        """The model's raw reply (a dict). Validation against the text is validate.py's job, not this method's."""
        if not self.ready():
            raise ExtractionFailed("claude_not_configured")
        system, prompt = prompts(masked_text, language)
        options = subscription_options(self.model, system, self.effort, {"type": "json_schema", "schema": contract.CLAUDE_OUTPUT_SCHEMA})
        code = "no_answer"
        for attempt, wait in enumerate(RETRY_WAITS_S):
            if wait:
                self.sleep(wait)
            try:
                result = final_result(run_sync(self.run_query or sdk_query, prompt, options, self.timeout_s))
            except ClaudeCallError as error:
                code = error.code
                if not is_transient(code):
                    break                       # a login or a hard error cannot be fixed by waiting
                continue
            if isinstance(result.structured_output, dict):
                return result.structured_output
            code = "no_structured_output"
        raise ExtractionFailed(code)
