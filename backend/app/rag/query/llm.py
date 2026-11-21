"""Gemma as a SUGGESTION engine for query intelligence (off by default: RAG_QI_LLM_ENABLED).

Only the question is sent (never document text), with the versioned prompt app/rag/prompts/query_intelligence/<version>/, strict markers
and a JSON schema. Every suggestion is then checked in code (safety.query_problem) by the caller. Any failure, refusal, uncertainty or
spent budget returns no suggestions and a code: the rules-only path continues, nothing is ever fatal. Nothing here logs text.
"""
import json
import time
from typing import List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.rag.context.tokens import CHAT_TEMPLATE_OVERHEAD, TokenCounter
from app.rag.generation.ollama_llm import LlmClient, LlmError
from app.rag.models import RagContext
from app.rag.prompting.assemble import boundary_for
from app.rag.prompting.registry import PromptTemplate, load_prompt
from app.rag.prompting.text_tools import neutralize
from app.rag.query.models import QueryUsage
from app.rag.settings import RagSettings

MAX_QUERY_CHARS = 200


class Suggestions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern=r"^(ok|uncertain|refuse)$")
    queries: List[str] = Field(default_factory=list)


def task_schema(max_items: int) -> dict:
    return {"type": "object",
            "properties": {"status": {"type": "string", "enum": ["ok", "uncertain", "refuse"]},
                           "queries": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": MAX_QUERY_CHARS}, "maxItems": max_items}},
            "required": ["status", "queries"], "additionalProperties": False}


class QueryModel:
    def __init__(self, settings: RagSettings, llm: LlmClient, counter: TokenCounter, template: Optional[PromptTemplate] = None) -> None:
        self.settings, self.llm, self.counter = settings, llm, counter
        self.template = template or load_prompt("query_intelligence", settings.query.prompt_version)

    def messages(self, ctx: RagContext, task: str, language: str, max_items: int) -> List[dict]:
        boundary = boundary_for(f"qi:{task}:{ctx.trace_id}")
        task_text = self.template.tasks[task].replace("{{max_items}}", str(max_items))
        system = self.template.render_system({"boundary": boundary, "task": task_text, "language": self.template.languages[language],
                                              "max_items": str(max_items)})
        user = self.template.render_user({"boundary": boundary, "question": neutralize(ctx.request.question)})
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def suggest(self, ctx: RagContext, task: str, language: str, max_items: int) -> Tuple[List[str], QueryUsage, Optional[str]]:
        """(suggested queries, usage after the call, problem code or None)."""
        qs, usage = self.settings.query, ctx.usage
        if not qs.llm_enabled:
            return [], usage, "llm_off"
        if usage.started_at and (time.monotonic() - usage.started_at) * 1000 > qs.max_query_time_ms:
            return [], usage, "time_budget"
        messages = self.messages(ctx, task, language, max_items)
        estimate = sum(self.counter.count(m["content"]) for m in messages) + CHAT_TEMPLATE_OVERHEAD + qs.llm_max_output_tokens
        if usage.llm_tokens + estimate > qs.max_llm_tokens:
            return [], usage, "token_budget"
        try:
            reply = self.llm.chat(messages, task_schema(max_items))
            parsed = Suggestions.model_validate(json.loads(reply.text))
        except (LlmError, ValueError, ValidationError):
            return [], usage.model_copy(update={"llm_tokens": usage.llm_tokens + estimate}), "model_failed"
        spent = (reply.prompt_tokens + reply.output_tokens) or estimate
        usage = usage.model_copy(update={"llm_tokens": usage.llm_tokens + spent})
        if parsed.status != "ok":
            return [], usage, f"model_{parsed.status}"
        return [q for q in parsed.queries if isinstance(q, str)][:max_items], usage, None

    @property
    def prompt_id(self) -> Tuple[str, str]:
        return self.template.version, self.template.content_hash


def qi_llm_settings(settings: RagSettings) -> RagSettings:
    """The answer model's settings with the shorter reply and timeout of query-intelligence calls."""
    return settings.model_copy(update={"llm_max_output_tokens": settings.query.llm_max_output_tokens, "llm_timeout_s": settings.query.llm_timeout_s})
