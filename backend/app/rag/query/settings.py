"""A4 query-intelligence settings, read from RAG_QI_* variables and validated at start-up with the other RAG settings.

The risky features are OFF by default (refinement is RAG_REFINEMENT_ENABLED in RagSettings): multi-query, decomposition, and every use of the
model for query intelligence. The defaults run only deterministic rules, which add no model call and no measurable latency.
Thresholds are UNTUNED until 15 lawyer-approved golden questions exist.
"""
from typing import Any, Callable, Dict, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator


class QuerySettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    understanding_enabled: bool = True
    extraction_enabled: bool = True  # explicit, certain filters from the question, for the metadata-filtered searches only
    rewrite_enabled: bool = True  # deterministic clean-up (filler, abbreviations, spelling, mixed-script spacing), added as an extra query
    llm_enabled: bool = False  # let Claude suggest rewrites, extra queries and sub-questions (every suggestion is checked in code)
    translate_enabled: bool = False  # Tamil <-> English rewrite by the model; off until evaluation shows it helps retrieval
    sufficiency_enabled: bool = True
    min_relevant_chunks: int = Field(1, ge=1, le=20)  # UNTUNED
    multi_query_enabled: bool = False
    multi_query_max: int = Field(3, ge=1, le=5)
    decomposition_enabled: bool = False
    decomposition_max: int = Field(3, ge=2, le=4)
    max_retrieval_calls: int = Field(24, ge=1, le=200)  # every search of every round counts
    max_query_time_ms: int = Field(20_000, ge=500, le=600_000)  # from the start of the request to the end of the last retrieval round
    max_llm_tokens: int = Field(2000, ge=0, le=20_000)  # query-intelligence model calls, prompt and reply together
    llm_max_output_tokens: int = Field(200, ge=32, le=1000)
    llm_timeout_s: int = Field(60, ge=5, le=600)
    prompt_version: str = Field("v1", pattern=r"^[a-z0-9][a-z0-9._-]{0,19}$")

    @model_validator(mode="after")
    def consistent(self) -> "QuerySettings":
        if self.translate_enabled and not self.llm_enabled:
            raise ValueError("translate_enabled needs llm_enabled")
        return self

    @classmethod
    def parse(cls, environ: Mapping[str, str]) -> Dict[str, Any]:
        """The RAG_QI_* values present in `environ`, converted; problems raise ValueError naming the variable."""
        values, problems = {}, []
        for name, convert in PARSERS.items():
            raw = environ.get("RAG_QI_" + name.upper())
            if raw is None or not raw.strip():
                continue
            try:
                values[name] = convert(raw.strip())
            except (TypeError, ValueError) as error:
                problems.append(f"RAG_QI_{name.upper()}: cannot read {raw!r} ({error})")
        if problems:
            raise ValueError("; ".join(problems))
        return values


def _bool(raw: str) -> bool:
    if raw.lower() in ("1", "true", "yes", "on"):
        return True
    if raw.lower() in ("0", "false", "no", "off"):
        return False
    raise ValueError("use true or false")


PARSERS: Dict[str, Callable[[str], Any]] = {name: (_bool if field.annotation is bool else field.annotation)
                                            for name, field in QuerySettings.model_fields.items()}
