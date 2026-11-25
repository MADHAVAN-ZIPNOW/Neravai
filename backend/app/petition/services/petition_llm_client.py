"""The petition model interface: structured fact extraction and small JSON questions, with one retry that names the problem.

The only implementation is ClaudePetitionClient (claude_petition_client.py), which supplies the model call (`_chat`) and the readiness check
(`status`). Claude is the only model provider (docs/llm-policy.md).

Nothing here logs the text sent to the model or the text it returns: both can hold client details."""
import logging
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.petition.schemas.case_facts_schema import ExtractedFacts
from app.petition.services.extraction_prompt import EXTRACTION_PROMPT, known_facts_text

log = logging.getLogger("app.petition_llm")
T = TypeVar("T", bound=BaseModel)


class PetitionLlmError(Exception):
    """Any problem talking to the model."""


class PetitionLlmUnavailable(PetitionLlmError):
    """The model service is not connected."""


class PetitionLlmBadResponse(PetitionLlmError):
    """The model answered, but not with usable JSON after one retry."""


def _error_summary(error: Exception) -> str:
    """Where the problem is, never the submitted value (which may be client data)."""
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors(
            include_url=False, include_context=False, include_input=False))[:600]
    return f"{type(error).__name__}: the answer was not valid JSON"


class PetitionLlmClient:
    """Base of the petition model clients. A subclass supplies `status` and `_chat`; everything else (prompts, JSON checks, retry) lives here."""

    def __init__(self, model: Optional[str] = None) -> None:
        self.model = model or ""

    def status(self) -> dict:
        """Used by the screen's model indicator. Must never raise."""
        raise NotImplementedError

    def _chat(self, messages: list[dict], json_mode: bool) -> str:
        raise NotImplementedError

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
            raise PetitionLlmBadResponse("The model did not return a usable answer.") from second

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
            raise PetitionLlmBadResponse("The model did not return usable facts. Please rephrase and try again.") from second
