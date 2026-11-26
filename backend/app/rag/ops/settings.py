"""A6 caching and observability settings, read from the exact RAG_* names below and validated at start-up with the other RAG settings.

RAG_CACHE_ENABLED, RAG_QUERY_CACHE_ENABLED, RAG_ANSWER_CACHE_ENABLED, RAG_CACHE_BACKEND, RAG_CACHE_TTL_SECONDS, RAG_CACHE_MAX_ENTRIES,
RAG_CACHE_REVALIDATE_ON_READ, RAG_TRACING_ENABLED, RAG_METRICS_ENABLED, RAG_TRACE_SENSITIVE_DATA, RAG_METRIC_SENSITIVE_DATA,
RAG_TRACE_BUFFER_SIZE.

Caching is OFF by default: a cache is used only when RAG_CACHE_ENABLED and its own flag are both true. The two *_SENSITIVE_DATA settings
exist only so that a deployment which sets them to true fails at start-up instead of silently believing they work: no setting can make
question, chunk, rewritten-query, compressed or answer text reach a trace, a metric or the cache. Revalidation of cached answers cannot be
switched off either (RAG_CACHE_REVALIDATE_ON_READ=false is refused).
"""
from typing import Any, Callable, Dict, Mapping

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OpsSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cache_enabled: bool = False  # master switch for both caches
    query_cache_enabled: bool = False  # retrieval results (chunk ids and scores only)
    answer_cache_enabled: bool = False  # verified answers, sealed, revalidated on every read
    cache_backend: str = "memory"  # memory (in this process) | redis (shared; needs RAG_CACHE_KEY_SECRET and a reachable Redis, else memory is used)
    cache_ttl_seconds: int = Field(300, ge=1, le=3600)  # conservative: at most one hour
    cache_max_entries: int = Field(1000, ge=1, le=20_000)  # per cache; the least recently used entry goes first
    cache_revalidate_on_read: bool = True
    tracing_enabled: bool = True
    metrics_enabled: bool = True
    trace_sensitive_data: bool = False
    metric_sensitive_data: bool = False
    trace_buffer_size: int = Field(200, ge=0, le=5000)  # recent traces kept in memory for the admin trace view (0 = none)

    @field_validator("trace_sensitive_data", "metric_sensitive_data")
    @classmethod
    def never_sensitive(cls, value: bool) -> bool:
        if value:
            raise ValueError("cannot be enabled: traces and metrics never hold question, document or answer text")
        return value

    @field_validator("cache_backend")
    @classmethod
    def known_backend(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ("memory", "redis"):
            raise ValueError("use memory or redis")
        return value

    @field_validator("cache_revalidate_on_read")
    @classmethod
    def always_revalidate(cls, value: bool) -> bool:
        if not value:
            raise ValueError("cannot be disabled: a cached answer is always checked again (access, live version, quotes) before use")
        return value

    @property
    def query_cache_on(self) -> bool:
        return self.cache_enabled and self.query_cache_enabled

    @property
    def answer_cache_on(self) -> bool:
        return self.cache_enabled and self.answer_cache_enabled

    @classmethod
    def parse(cls, environ: Mapping[str, str]) -> Dict[str, Any]:
        values, problems = {}, []
        for name, convert in PARSERS.items():
            raw = environ.get("RAG_" + name.upper())
            if raw is None or not raw.strip():
                continue
            try:
                values[name] = convert(raw.strip())
            except (TypeError, ValueError) as error:
                problems.append(f"RAG_{name.upper()}: cannot read {raw!r} ({error})")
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
                                            for name, field in OpsSettings.model_fields.items()}
