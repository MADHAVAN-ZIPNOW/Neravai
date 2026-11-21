"""RAG settings: typed, validated when the application starts, read from RAG_* environment variables.

A bad value stops start-up with one message listing every problem, so a typo can never silently change behaviour. Defaults are the
Phase A decisions; thresholds marked UNTUNED are guesses until 15 lawyer-approved golden questions exist.
"""
import json
import os
from typing import Any, Callable, Dict, Literal, Mapping, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.rag.ops.settings import OpsSettings
from app.rag.quality.settings import QualitySettings
from app.rag.query.settings import QuerySettings

KNOWN_METHODS = ("dense", "bm25", "metadata_dense", "metadata_bm25", "colbert", "multivector")
DEFAULT_PLAN = ("dense", "bm25", "metadata_dense", "metadata_bm25")  # ColBERT and multi-vector are off unless named here AND enabled
DEFAULT_FALLBACK = {"dense": ["bm25", "metadata_bm25"], "metadata_dense": ["metadata_bm25"], "bm25": ["dense"], "metadata_bm25": ["metadata_dense"]}
HARD_MAX_REFINEMENTS = 1  # A4 decision: at most one refinement round; no setting can raise this
DEFAULT_AUTHORITY_WEIGHTS = {"document_type": 0.35, "court_level": 0.25, "official": 0.15, "recency": 0.15, "reliability": 0.10}  # UNTUNED


class RagSettingsError(ValueError):
    """The RAG configuration is invalid (the message lists every problem)."""


class RagSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # retrieval plan, deadlines, resilience
    search_plan: Tuple[str, ...] = DEFAULT_PLAN
    search_top_k: int = Field(30, ge=1, le=100)
    search_timeout_ms: int = Field(1200, ge=50, le=60_000)
    retrieval_deadline_ms: int = Field(2000, ge=100, le=120_000)
    total_retrieval_budget_ms: int = Field(6000, ge=100, le=300_000)  # all rounds together, refinement included
    retry_max: int = Field(1, ge=0, le=3)
    retry_base_ms: int = Field(50, ge=1, le=5000)
    breaker_failures: int = Field(5, ge=1, le=100)
    breaker_window_s: int = Field(30, ge=1, le=3600)
    breaker_open_s: int = Field(20, ge=1, le=3600)
    fallback_map: Dict[str, Tuple[str, ...]] = Field(default_factory=lambda: {k: tuple(v) for k, v in DEFAULT_FALLBACK.items()})
    # freshness
    as_of_enabled: bool = True
    max_version_age_days: int = Field(0, ge=0, le=36_500)  # 0 = no expiry (the schema has no expiry concept)
    # diversity: the cap runs AFTER fusion, never during retrieval, so the strongest evidence is never discarded early
    max_chunks_per_document: int = Field(3, ge=1, le=20)
    document_type_caps: Dict[str, int] = Field(default_factory=dict)  # per-type override of the per-document cap
    document_type_max_chunks: Dict[str, int] = Field(default_factory=dict)  # per-type limit on the final evidence, e.g. {"land_record": 3}
    document_type_weights: Dict[str, float] = Field(default_factory=dict)  # per-type score multiplier; neutral (1.0) when absent
    evidence_max_chunks: int = Field(8, ge=1, le=20)  # global cap on the final evidence, after reranking
    evidence_token_budget: int = Field(2700, ge=256, le=32_768)  # enforced on the final selection in Phase C, with the real tokenizer
    # authority
    authority_enabled: bool = True
    authority_weights: Dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_AUTHORITY_WEIGHTS))
    authority_max_boost: float = Field(0.25, ge=0.0, le=0.5)
    # evidence sufficiency (UNTUNED defaults)
    min_evidence_chunks: int = Field(2, ge=1, le=20)
    min_term_coverage: float = Field(0.5, ge=0.0, le=1.0)
    min_dense_similarity: float = Field(0.8, ge=0.0, le=1.0)
    table_cue_ratio: float = Field(0.5, ge=0.0, le=1.0)  # share of table chunks among the top candidates that makes a question a table question
    table_accept_equivalent: bool = False  # accept a table value written in another notation (digits, separators, dates)? off: exact only
    # refinement and reranking
    refinement_enabled: bool = False  # off until tests and evaluation show the loop is safe and useful
    max_refinements: int = Field(HARD_MAX_REFINEMENTS, ge=0, le=HARD_MAX_REFINEMENTS)
    rerank_enabled: bool = False  # stays off until it passes its enable rule
    # generation. "ollama": local Gemma, nothing leaves this machine. "claude": the Anthropic API (question and evidence passages are SENT
    # to Anthropic; "claude" logs in with CLAUDE_CODE_OAUTH_TOKEN (subscription), "claude_api" with ANTHROPIC_API_KEY). Every A3 check applies.
    llm_provider: Literal["ollama", "claude", "claude_api"] = "ollama"  # claude: subscription (Agent SDK); claude_api: API key
    claude_model: str = Field("claude-opus-5-5", pattern=r"^claude-[a-z0-9-]{3,60}$")
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    claude_max_tokens: int = Field(16000, ge=256, le=64000)  # includes the model's thinking; non-streaming requests stay under 16k
    llm_model: str = "gemma3:4b-it-q4_K_M"
    llm_base_url: str = ""  # empty: OLLAMA_BASE_URL, then http://localhost:11434
    llm_num_ctx: int = Field(4096, ge=1024, le=131_072)  # the whole prompt plus the answer must fit
    llm_max_output_tokens: int = Field(640, ge=64, le=8192)
    llm_timeout_s: int = Field(180, ge=5, le=1800)
    llm_seed: int = 7  # with temperature 0 the same prompt gives the same answer
    llm_max_concurrent: int = Field(1, ge=1, le=8)  # one GPU: extra requests wait their turn
    llm_queue_timeout_s: int = Field(30, ge=0, le=600)
    prompt_version: str = Field("v1", pattern=r"^[a-z0-9][a-z0-9._-]{0,19}$")
    tokenizer_path: str = "/models/gemma3-tokenizer"  # the real Gemma tokenizer files (tokenizer.json)
    allow_legal_advice: bool = False  # off: the model only reports what the documents say
    answer_max_claims: int = Field(3, ge=1, le=12)  # at about 8 tokens a second a long Tamil answer takes a minute: keep answers short
    min_quote_chars: int = Field(12, ge=3, le=200)  # a supporting quote shorter than this proves nothing
    max_confidence: Literal["low", "medium", "high"] = "medium"  # "high" stays unused until an entailment check exists (not built yet)
    # request and endpoint
    question_max_chars: int = Field(2000, ge=10, le=10_000)
    history_max_turns: int = Field(6, ge=0, le=20)
    endpoint_enabled: bool = False  # off everywhere unless explicitly switched on
    endpoint_audit_enabled: bool = True  # mandatory while the endpoint is on
    query: QuerySettings = Field(default_factory=QuerySettings)  # A4 query intelligence (RAG_QI_*)
    quality: QualitySettings = Field(default_factory=QualitySettings)  # A5 retrieval quality (RAG_QUALITY_*)
    ops: OpsSettings = Field(default_factory=OpsSettings)  # A6 caching, tracing and metrics (exact names in app/rag/ops/settings.py)

    @field_validator("search_plan")
    @classmethod
    def plan_is_known(cls, value: Tuple[str, ...]) -> Tuple[str, ...]:
        unknown = [m for m in value if m not in KNOWN_METHODS]
        if not value or unknown or len(set(value)) != len(value):
            raise ValueError(f"must be a non-empty list of distinct methods from {', '.join(KNOWN_METHODS)}" + (f" (unknown: {unknown})" if unknown else ""))
        return value

    @field_validator("fallback_map")
    @classmethod
    def fallback_is_known(cls, value: Dict[str, Tuple[str, ...]]) -> Dict[str, Tuple[str, ...]]:
        bad = {k for k in value if k not in KNOWN_METHODS} | {m for v in value.values() for m in v if m not in KNOWN_METHODS}
        if bad:
            raise ValueError(f"unknown method(s) {sorted(bad)}")
        return value

    @field_validator("document_type_caps", "document_type_max_chunks")
    @classmethod
    def limits_are_positive(cls, value: Dict[str, int]) -> Dict[str, int]:
        if any(not isinstance(n, int) or n < 1 for n in value.values()):
            raise ValueError("every limit must be a whole number of at least 1")
        return value

    @field_validator("document_type_weights")
    @classmethod
    def weights_are_sane(cls, value: Dict[str, float]) -> Dict[str, float]:
        if any(not 0 < w <= 10 for w in value.values()):
            raise ValueError("every weight must be above 0 and at most 10")
        return value

    @field_validator("authority_weights")
    @classmethod
    def authority_weights_valid(cls, value: Dict[str, float]) -> Dict[str, float]:
        if any(w < 0 for w in value.values()) or sum(value.values()) <= 0:
            raise ValueError("weights must not be negative and must not all be zero")
        return value

    @model_validator(mode="after")
    def settings_agree(self) -> "RagSettings":
        problems = []
        if self.total_retrieval_budget_ms < self.retrieval_deadline_ms:
            problems.append("total_retrieval_budget_ms must be at least retrieval_deadline_ms")
        if self.evidence_max_chunks < self.min_evidence_chunks:
            problems.append("evidence_max_chunks must be at least min_evidence_chunks")
        if self.endpoint_enabled and not self.endpoint_audit_enabled:
            problems.append("the endpoint cannot be enabled with audit logging off")
        if self.llm_num_ctx < self.llm_max_output_tokens + 1024:
            problems.append("llm_num_ctx must leave at least 1024 tokens for the prompt after the answer")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def cap_for(self, document_type: Optional[str]) -> int:
        """Most chunks one document may keep in the candidates (a per-type override wins over the general cap)."""
        return self.document_type_caps.get(document_type or "", self.max_chunks_per_document)

    def weight_for(self, document_type: Optional[str]) -> float:
        return self.document_type_weights.get(document_type or "", 1.0)

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "RagSettings":
        """Read RAG_<FIELD> variables. Raises RagSettingsError naming every bad variable."""
        environ = os.environ if environ is None else environ
        values: Dict[str, Any] = {}
        problems = []
        for name, parse in PARSERS.items():
            raw = environ.get("RAG_" + name.upper())
            if raw is None or raw.strip() == "":
                continue
            try:
                values[name] = parse(raw.strip())
            except (ValueError, TypeError) as error:
                problems.append(f"RAG_{name.upper()}: cannot read {raw!r} ({error})")
        for name, nested in (("query", QuerySettings), ("quality", QualitySettings), ("ops", OpsSettings)):
            try:
                values[name] = nested.parse(environ)
            except ValueError as error:
                problems.append(str(error))
        if problems:
            raise RagSettingsError("; ".join(problems))
        try:
            return cls(**values)
        except ValidationError as error:
            raise RagSettingsError("; ".join(f"{env_name(e['loc'])}: {e['msg']}" for e in error.errors())) from None


NESTED_PREFIXES = {"query": "RAG_QI_", "quality": "RAG_QUALITY_", "ops": "RAG_"}


def env_name(location: tuple) -> str:
    """The environment variable a validation error is about: RAG_<FIELD>, or RAG_QI_<FIELD> for the query-intelligence settings."""
    parts = [str(p) for p in location]
    if parts and parts[0] in NESTED_PREFIXES:
        return NESTED_PREFIXES[parts[0]] + ("_".join(parts[1:]).upper() or "SETTINGS")
    return "RAG_" + (".".join(parts).upper() or "SETTINGS")


def _bool(raw: str) -> bool:
    lowered = raw.lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    raise ValueError("use true or false")


def _csv(raw: str) -> Tuple[str, ...]:
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _json_dict(raw: str) -> dict:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("must be a JSON object")
    return value


def _fallback(raw: str) -> dict:
    return {key: tuple(values) for key, values in _json_dict(raw).items()}


PARSERS: Dict[str, Callable[[str], Any]] = {
    "search_plan": _csv, "search_top_k": int, "search_timeout_ms": int, "retrieval_deadline_ms": int, "total_retrieval_budget_ms": int,
    "retry_max": int, "retry_base_ms": int, "breaker_failures": int, "breaker_window_s": int, "breaker_open_s": int, "fallback_map": _fallback,
    "as_of_enabled": _bool, "max_version_age_days": int, "max_chunks_per_document": int, "document_type_caps": _json_dict,
    "document_type_max_chunks": _json_dict, "document_type_weights": _json_dict, "evidence_max_chunks": int, "evidence_token_budget": int,
    "authority_enabled": _bool, "authority_weights": _json_dict, "authority_max_boost": float, "min_evidence_chunks": int,
    "min_term_coverage": float, "min_dense_similarity": float, "table_cue_ratio": float, "table_accept_equivalent": _bool,
    "refinement_enabled": _bool, "max_refinements": int, "rerank_enabled": _bool, "question_max_chars": int, "history_max_turns": int,
    "endpoint_enabled": _bool, "endpoint_audit_enabled": _bool,
    "llm_provider": str, "claude_model": str, "claude_effort": str, "claude_max_tokens": int,
    "llm_model": str, "llm_base_url": str, "llm_num_ctx": int, "llm_max_output_tokens": int, "llm_timeout_s": int, "llm_seed": int,
    "llm_max_concurrent": int, "llm_queue_timeout_s": int, "prompt_version": str, "tokenizer_path": str, "allow_legal_advice": _bool,
    "answer_max_claims": int, "min_quote_chars": int, "max_confidence": str,
}
