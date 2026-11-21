"""The only values a span may carry. Every attribute key must be on the allow-list below and its value must have the expected form:
numbers and booleans, short codes with no spaces, the configured user name, or a stage detail made of `key=value` codes. Anything else
is dropped and counted (`rejected`); the tests require that count to stay 0, so code that tries to trace text fails them.
OpenTelemetry-style names (`gen_ai.*`, `error.type`, `http.*`, `enduser.*`) are used where a convention exists.
"""
import re
from typing import Any, Dict, Tuple

CODE = re.compile(r"^[A-Za-z0-9_.:/+\-]{1,120}$")  # one token: a code, a hash, a model name, a path to a model
USER = re.compile(r"^[A-Za-z0-9_.@+\-]{1,64}$")
DETAIL = re.compile(r"^[A-Za-z0-9_.:/+,\-]+(?:=[A-Za-z0-9_.:/+,\-]*)?(?: [A-Za-z0-9_.:/+\-]+=[A-Za-z0-9_.:/+,\-]*)*$")  # "code" or "code k=v k=v" or "k=v k=v"
MAX_DETAIL = 240

CODE_KEYS = frozenset({
    "rag.stage", "rag.stage.outcome", "rag.stop_reason", "rag.answer.status", "rag.answer.confidence", "rag.refusal.reason",
    "rag.language", "rag.cache.name", "rag.cache.outcome", "rag.cache.reason", "rag.search.method", "rag.search.status",
    "rag.search.dependency", "rag.prompt.version", "rag.prompt.hash", "rag.config.fingerprint", "rag.endpoint", "rag.verdict",
    "error.type", "gen_ai.operation.name", "gen_ai.system", "gen_ai.request.model", "gen_ai.response.model", "http.request.method",
    "http.route", "enduser.role", "rag.breaker.state", "rag.feature",
})
USER_KEYS = frozenset({"enduser.id"})
DETAIL_KEYS = frozenset({"rag.stage.detail"})
NUMBER_KEYS = frozenset({
    "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.request.max_tokens", "gen_ai.request.seed", "gen_ai.request.temperature",
    "rag.llm.load_ms", "rag.llm.queue_wait_ms", "rag.llm.cold_start", "http.response.status_code", "rag.degraded", "rag.cache.entries",
    "rag.retrieval_calls", "rag.search.attempts", "rag.search.hits", "rag.citations", "rag.citations.removed", "rag.claims.proposed",
    "rag.claims.kept", "rag.claims.dropped", "rag.grounding.dropped", "rag.evidence.tokens", "rag.evidence.sources", "rag.budget.tokens",
    "rag.prompt.tokens", "rag.refinement.rounds", "rag.sub_questions", "rag.conflicts", "rag.partial",
})
NUMBER_PREFIXES = ("rag.count.",)


def _number_key(key: str) -> bool:
    return key in NUMBER_KEYS or key.startswith(NUMBER_PREFIXES)


def clean_value(key: str, value: Any) -> Tuple[bool, Any]:
    """(accepted, value). Never raises."""
    if value is None:
        return False, None
    if _number_key(key):
        if isinstance(value, bool):
            return True, value
        if isinstance(value, (int, float)):
            return True, round(value, 3) if isinstance(value, float) else value
        return False, None
    if not isinstance(value, str):
        return False, None
    if key in CODE_KEYS and CODE.match(value):
        return True, value
    if key in USER_KEYS and USER.match(value):
        return True, value
    if key in DETAIL_KEYS and len(value) <= MAX_DETAIL and DETAIL.match(value):
        return True, value
    return False, None


def clean(attributes: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """(accepted attributes, number rejected). None values are simply left out and are not counted as rejections."""
    kept, rejected = {}, 0
    for key, value in attributes.items():
        if value is None:
            continue
        ok, cleaned = clean_value(key, value)
        if ok:
            kept[key] = cleaned
        else:
            rejected += 1
    return kept, rejected
