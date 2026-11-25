"""Runs the scenarios through the REAL pipeline (planner, searches, fusion, every A4/A5 stage, A3 context and checks) against the invented
corpus in a throwaway database, once per configuration, and measures each run. Production settings and data are never touched: each
configuration is a RagSettings built here, and the database is created and dropped by seed.throwaway_database.
"""
import dataclasses
import time
from typing import Callable, Dict, List, Optional, Sequence

from app.core.config import settings as app_settings
from app.db import connection
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest, UserScope
from app.rag.quality.eval.embedders import EMBEDDERS
from app.rag.quality.eval.metrics import ScenarioResult, measure
from app.rag.quality.eval.scenarios import SCENARIOS, Scenario
from app.rag.quality.eval.seed import load_corpus, throwaway_database
from app.rag.quality.eval.simulated import SimulatedLlm
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.service import RagService
from app.rag.settings import RagSettings
from app.search.access import AccessScope

# evidence_max_chunks=4: the invented corpus is tiny, so with the production cap (8) nearly every chunk reaches the prompt and selection
# never matters; a tighter cap reproduces the pressure of the real 36k-chunk corpus, where far more candidates compete for the budget.
BASE = dict(endpoint_enabled=True, search_timeout_ms=8000, retrieval_deadline_ms=10000, total_retrieval_budget_ms=10000, evidence_max_chunks=4,
            min_evidence_chunks=1)

MMARCO, BGE = "/models/mmarco-mMiniLMv2-L12-H384-v1", "/models/bge-reranker-v2-m3"

# name -> changes from the production defaults. "baseline" is A3 + A4 defaults with every A5 feature switched off.
CONFIGS: Dict[str, dict] = {
    "baseline": {"quality": {"diversity_enabled": False}},
    "diversity": {},
    "diversity+expansion": {"quality": {"neighbor_expansion_enabled": True}},
    "diversity+parent_section": {"quality": {"parent_section_enabled": True}},
    "diversity+table": {"quality": {"table_context_enabled": True}},
    "diversity+compression": {"quality": {"compression_enabled": True}},
    "quality-all": {"quality": {"table_context_enabled": True, "compression_enabled": True, "neighbor_expansion_enabled": True}},
    "baseline+rerank-heuristic": {"rerank_enabled": True, "quality": {"diversity_enabled": False, "rerank_model": "heuristic", "rerank_timeout_ms": 60000}},
    "baseline+rerank-mmarco": {"rerank_enabled": True, "quality": {"diversity_enabled": False, "rerank_model": MMARCO, "rerank_timeout_ms": 60000}},
    "baseline+rerank-bge": {"rerank_enabled": True, "quality": {"diversity_enabled": False, "rerank_model": BGE, "rerank_timeout_ms": 60000}},
    "quality-all+rerank-mmarco": {"rerank_enabled": True, "quality": {"table_context_enabled": True, "compression_enabled": True,
                                                                   "neighbor_expansion_enabled": True, "rerank_model": MMARCO, "rerank_timeout_ms": 60000}},
    "quality-all+rerank-bge": {"rerank_enabled": True, "quality": {"table_context_enabled": True, "compression_enabled": True,
                                                                "neighbor_expansion_enabled": True, "rerank_model": BGE, "rerank_timeout_ms": 60000}},
}


class WhitespaceCounter:
    """Used only when no tokenizer file is mounted; token figures are then approximate and the report says so."""

    def count(self, text: str) -> int:
        return len(text.split())

    def truncate(self, text: str, max_tokens: int) -> str:
        return " ".join(text.split()[:max(0, max_tokens)])


def build_settings(changes: dict) -> RagSettings:
    base = RagSettings(**BASE)
    quality = base.quality.model_copy(update=changes.get("quality", {}))
    query = base.query.model_copy(update=changes.get("query", {}))
    top = {k: v for k, v in changes.items() if k not in ("quality", "query")}
    return base.model_copy(update={**top, "quality": quality, "query": query})


def counter_for(config: RagSettings):
    try:
        from app.rag.context.tokens import token_counter
        return token_counter(config.tokenizer_path), "e5 tokenizer"
    except Exception:  # noqa: BLE001 - the tokenizer is optional for the evaluation
        return WhitespaceCounter(), "whitespace (approximate)"


def run(admin_url: str, embedder_name: str = "hash", model: str = "simulated", configs: Optional[Sequence[str]] = None,
        scenarios: Sequence[Scenario] = SCENARIOS, llm_factory: Optional[Callable] = None, service_hook: Optional[Callable] = None) -> dict:
    """{"meta": {...}, "results": {config: [ScenarioResult, ...]}}. `service_hook(service, settings)` may attach an evaluated component."""
    embedder = EMBEDDERS[embedder_name]()
    names = list(configs or CONFIGS)
    results: Dict[str, List[ScenarioResult]] = {}
    with throwaway_database(admin_url) as url:
        keys, _ = load_corpus(url, embedder)
        original = connection.settings
        connection.settings = dataclasses.replace(app_settings, database_url=url)
        try:
            for name in names:
                config = build_settings(CONFIGS[name])
                counter, counter_label = counter_for(config)
                llm = llm_factory(config) if llm_factory else SimulatedLlm()
                service = RagService(config, counter=counter, llm=llm, orchestrator=ConcurrentOrchestrator(config, embed=embedder.query),
                                     metrics=RagMetrics())
                if service_hook:
                    service_hook(service, config, name)
                results[name] = [run_one(service, scenario, keys) for scenario in scenarios]
        finally:
            connection.settings = original
    meta = {"embedder": embedder.label, "model": getattr(llm, "model", model), "token_counter": counter_label, "scenarios": len(scenarios),
            "evidence_cap": BASE["evidence_max_chunks"],
            "level": "seed-document smoke test (invented corpus, author labels): NOT a real retrieval evaluation, NOT a golden-question evaluation"}
    return {"meta": meta, "results": results}


def run_one(service: RagService, scenario: Scenario, keys: Dict[int, str]) -> ScenarioResult:
    scope = UserScope(username="eval", role="viewer", access=AccessScope(folders=scenario.scope))
    started = time.perf_counter()
    ctx, answer = service._run(RagRequest(question=scenario.question, filters=scenario.filters), scope)
    return measure(scenario, ctx, answer, keys, (time.perf_counter() - started) * 1000)


def default_hook(service: RagService, config: RagSettings, name: str) -> None:
    """Attaches components that a configuration evaluates but production does not build by itself (none in the baseline)."""
    stage = next((s for s in service.runner.stages if s.name == "rerank"), None)
    if config.rerank_enabled and stage is not None and hasattr(stage.reranker, "warm"):
        stage.reranker.warm()  # load the model before timing, so latency measures scoring, not loading
