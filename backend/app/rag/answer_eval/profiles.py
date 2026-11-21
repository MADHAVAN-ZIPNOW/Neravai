"""Named configurations the evaluation runs (each is a RagSettings built here; production settings are never read or changed).

The layers follow the build phases: A3 is the answer path alone (no query understanding, sufficiency, diversity or caches), A4 adds the
code-side query intelligence (its defaults), A5 adds the retrieval-quality features, A6 adds the caches. "current" is today's defaults.
"""
from dataclasses import dataclass
from typing import Dict, List

from app.rag.settings import RagSettings

# the evaluation corpus is tiny: a tighter evidence cap than production (8) makes evidence selection matter, as in the A5 evaluation
EVAL_BASE = dict(endpoint_enabled=True, search_timeout_ms=8000, retrieval_deadline_ms=10000, total_retrieval_budget_ms=10000,
                 evidence_max_chunks=4, min_evidence_chunks=1)
A3_ONLY = {"query": {"understanding_enabled": False, "extraction_enabled": False, "rewrite_enabled": False, "sufficiency_enabled": False},
           "quality": {"diversity_enabled": False}}
A4 = {"quality": {"diversity_enabled": False}}
A5_ON = {"table_context_enabled": True, "compression_enabled": True, "neighbor_expansion_enabled": True, "diversity_enabled": True,
         "rerank_model": "heuristic", "rerank_timeout_ms": 60000}
A5 = {"rerank_enabled": True, "quality": A5_ON}
CACHES = {"ops": {"cache_enabled": True, "query_cache_enabled": True, "answer_cache_enabled": True}}
MODEL_ON = {"query": {"llm_enabled": True, "multi_query_enabled": True, "decomposition_enabled": True}, "refinement_enabled": True}

PROFILES: Dict[str, dict] = {
    "a3": A3_ONLY,
    "a3_a4": A4,
    "a3_a4_a5": A5,
    "a3_a4_a5_a6": {**A5, **CACHES},
    "current": {},
    "cache_off": {},
    "cache_on": CACHES,
    "a4_model_off": {"query": {"llm_enabled": False, "multi_query_enabled": False, "decomposition_enabled": False}},
    "a4_model_on": MODEL_ON,
    "a5_quality_off": {"rerank_enabled": False, "quality": {"diversity_enabled": False}},
    "a5_quality_on": A5,
}
REGRESSION_PROFILES: List[str] = list(PROFILES)


@dataclass(frozen=True)
class Profile:
    name: str
    settings: RagSettings

    @property
    def cache_on(self) -> bool:
        return self.settings.ops.query_cache_on or self.settings.ops.answer_cache_on


def build_settings(changes: dict, base: dict = EVAL_BASE) -> RagSettings:
    settings = RagSettings(**base)
    nested = {name: getattr(settings, name).model_copy(update=changes.get(name, {})) for name in ("query", "quality", "ops")}
    top = {k: v for k, v in changes.items() if k not in nested}
    built = settings.model_copy(update={**top, **nested})
    return RagSettings.model_validate(built.model_dump())  # re-run every validator on the combined settings


def profile(name: str, overrides: dict = None) -> Profile:
    if name not in PROFILES:
        raise KeyError(f"unknown profile {name!r}; known: {', '.join(PROFILES)}")
    changes = {**PROFILES[name]}
    for key, value in (overrides or {}).items():
        changes[key] = {**changes.get(key, {}), **value} if isinstance(value, dict) else value
    return Profile(name, build_settings(changes))
