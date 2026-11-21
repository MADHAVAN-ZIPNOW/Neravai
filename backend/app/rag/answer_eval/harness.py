"""Runs the seed evaluation against a THROWAWAY database: creates it from an admin URL (the 'postgres' database of a preview server, never
the live one), migrates it, loads the invented A7 corpus, builds the real service per profile (real searches, fusion, every stage, the
Postgres live-state fingerprint and cache revalidation) and drops the database afterwards.

Models: `simulated` is the A5 extractive stand-in (fast, repeatable) that also follows the prompt's advice rule; it never blends or invents,
so blending and invented-fact results need `gemma` (local Ollama). Real lawyer datasets are NOT run here: they reference real client
documents, and no evaluation may use those until an approved environment for it exists.
"""
import dataclasses
import json
from contextlib import contextmanager
from typing import Callable, Iterator, Optional, Sequence, Tuple

import psycopg
from psycopg.rows import dict_row

from app.core.config import settings as app_settings
from app.db import connection
from app.rag.answer_eval.corpus import CORPUS_A7
from app.rag.answer_eval.profiles import Profile
from app.rag.answer_eval.runner import EvalRunner
from app.rag.answer_eval.world import FaultyLlm, FaultyOrchestrator, Faults, PostgresOracle
from app.rag.generation.ollama_llm import LlmReply
from app.rag.metrics import RagMetrics
from app.rag.quality.eval.embedders import EMBEDDERS
from app.rag.quality.eval.runner import counter_for
from app.rag.quality.eval.seed import load_corpus, throwaway_database
from app.rag.quality.eval.simulated import QUESTION, SimulatedLlm
from app.rag.query.understanding import requests_legal_advice
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.service import RagService


class RuleFollowingSimulatedLlm(SimulatedLlm):
    """The extractive stand-in, plus the prompt's rule it would otherwise ignore: a request for legal advice is refused as such."""
    model = "simulated-extractive (follows the advice rule)"

    def chat(self, messages: list, schema: dict) -> LlmReply:
        question = QUESTION.search(messages[1]["content"]).group(1)
        if requests_legal_advice(question):
            self.calls += 1
            body = {"status": "insufficient_evidence", "refusal_reason": "advice_not_permitted", "claims": [], "conflicting_source_ids": [],
                    "confidence": "low"}
            return LlmReply(text=json.dumps(body), model=self.model, prompt_tokens=0, output_tokens=0, latency_ms=0.0)
        return super().chat(messages, schema)


def model_factory(name: str) -> Callable:
    if name in ("gemma", "claude"):  # the profile settings say which (run_seed sets llm_provider=claude for "claude")
        from app.rag.generation.providers import make_llm
        return make_llm
    return lambda settings: RuleFollowingSimulatedLlm()


@contextmanager
def seed_world(admin_url: str, embedder_name: str = "hash") -> Iterator[Tuple[str, dict, object]]:
    """(database url, seed chunk key -> chunk id, embedder) for the life of the block; the database is dropped afterwards."""
    embedder = EMBEDDERS[embedder_name]()
    with throwaway_database(admin_url) as url:
        _, keys = load_corpus(url, embedder, CORPUS_A7)
        original = connection.settings
        connection.settings = dataclasses.replace(app_settings, database_url=url)
        try:
            yield url, keys, embedder
        finally:
            connection.settings = original


def service_builder(embedder, model: str, label: list) -> Callable:
    factory = model_factory(model)

    def build(config, observer) -> Tuple[RagService, Faults]:
        counter, counter_label = counter_for(config)
        llm = factory(config)
        faults = Faults(FaultyLlm(llm), FaultyOrchestrator(ConcurrentOrchestrator(config, embed=embedder.query)))
        label[:] = [counter_label, getattr(llm, "model", model)]
        qi_llm = None if model in ("gemma", "claude") else llm  # a simulated run never calls Ollama, also not for query suggestions (a4_model_on)
        return RagService(config, counter=counter, llm=faults.llm, orchestrator=faults.orchestrator, metrics=RagMetrics(), observer=observer,
                          qi_llm=qi_llm), faults
    return build


def run_seed(admin_url: str, questions: Sequence, profiles: Sequence[Profile], embedder_name: str = "hash", model: str = "simulated",
             probe: bool = True) -> Tuple[list, set, dict]:
    """(records, sensitive strings, run facts) for the given questions and profiles on a fresh throwaway database."""
    label: list = ["?", model]
    with seed_world(admin_url, embedder_name) as (url, keys, embedder):
        with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
            runner = EvalRunner(service_builder(embedder, model, label), PostgresOracle(conn, keys), probe=probe)
            records = runner.run(questions, profiles)
    return records, runner.sensitive, {"embedder": embedder.label, "token_counter": label[0], "model": label[1]}


def refuse_lawyer_run(origin: str) -> Optional[str]:
    if origin == "lawyer":
        return ("lawyer datasets are validated and imported, but not run: they reference real client documents and no evaluation may use those "
                "until an approved environment exists (see docs/rag-evaluation.md)")
    return None
