"""The retrieval orchestrator: runs a RetrievalPlan and returns what could be retrieved, honestly marked.

Wave 1 runs every planned search at once (see execution.py). If some failed, wave 2 tries the configured fallback substitutes
(settings.fallback_map, for example dense -> bm25) that the plan did not already include, if time remains. Then:
  degraded     some planned search failed, timed out, was skipped by an open breaker, or a shared dependency (embedding) failed
  unavailable  no search produced a result at all: the caller must answer "insufficient evidence / system unavailable", never an answer
An empty result from searches that all ran fine is NOT a failure (it is simply no evidence; the sufficiency check decides what that means).
ColBERT and multi-vector are not registered: a plan that names them gets a skipped run.
"""
import logging
import random
import time
from typing import Callable, Dict, List, Mapping, Optional, Protocol

from app.rag.models import RetrievalPlan, RetrievalResult, SearchRun
from app.rag.retrieval.connections import ConnectionProvider, PostgresConnections
from app.rag.retrieval.execution import FAILED, Outcome, SearchExecutor, Unit, log_run
from app.rag.retrieval.planner import validate_plan
from app.rag.retrieval.resilience import BreakerRegistry
from app.rag.retrieval.retrievers import QueryVector, Retriever, default_embed, default_retrievers
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.retrieval")
MIN_FALLBACK_S = 0.05  # a fallback search is only started if at least this much time is left


class RetrievalOrchestrator(Protocol):
    def run(self, plan: RetrievalPlan, trace_id: str) -> RetrievalResult: ...


class ConcurrentOrchestrator:
    def __init__(self, settings: RagSettings, retrievers: Optional[Mapping[str, Retriever]] = None,
                 connections: Optional[ConnectionProvider] = None, embed: Callable = default_embed,
                 breakers: Optional[BreakerRegistry] = None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Optional[random.Random] = None,
                 sink: Callable[[str, SearchRun], None] = log_run, poll_s: float = 0.005) -> None:
        self.settings, self.embed, self.clock = settings, embed, clock
        self.retrievers = dict(retrievers) if retrievers is not None else default_retrievers()
        self.breakers = breakers or BreakerRegistry(settings)  # long-lived: breaker state must survive from request to request
        self.executor = SearchExecutor(self.retrievers, settings, connections or PostgresConnections(), self.breakers, clock=clock, sleep=sleep,
                                       rng=rng, poll_s=poll_s, sink=sink)
        self.sink = sink

    def run(self, plan: RetrievalPlan, trace_id: str) -> RetrievalResult:
        validate_plan(plan)
        started = self.clock()
        deadline = started + self.settings.retrieval_deadline_ms / 1000.0
        vectors = {q.query_id: QueryVector(q.text, self.embed, self.breakers.get("embedding")) for q in plan.queries}
        units = [Unit(q, m, plan.filters_for(m)) for q in plan.queries for m in plan.methods if m in self.retrievers]
        skipped = [self._skipped(m, "NotRegistered", trace_id) for _q in plan.queries for m in plan.methods if m not in self.retrievers]
        outcomes = self.executor.execute(units, vectors, plan.top_k, deadline, trace_id)
        failed = [o for o in outcomes if o.run.status in FAILED]
        fallback_units = self._fallback_units(plan, units, failed)
        extra: List[Outcome] = []
        if fallback_units:
            if deadline - self.clock() >= MIN_FALLBACK_S:
                extra = self.executor.execute(fallback_units, vectors, plan.top_k, deadline, trace_id)
            else:
                skipped += [self._skipped(u.method, "DeadlineExhausted", trace_id, u.fallback_for) for u in fallback_units]
        return self._result(outcomes, extra, skipped, failed, started, trace_id)

    def _fallback_units(self, plan: RetrievalPlan, units: List[Unit], failed: List[Outcome]) -> List[Unit]:
        """Substitutes for failed methods: configured, registered, not already planned or chosen, and runnable with the plan's filters."""
        chosen = {(u.query.query_id, u.method) for u in units}
        extra: List[Unit] = []
        for outcome in failed:
            for method in self.settings.fallback_map.get(outcome.unit.method, ()):
                key = (outcome.unit.query.query_id, method)
                if key in chosen or method not in self.retrievers:
                    continue
                if method.startswith("metadata_") and plan.metadata_filters is None:
                    continue
                chosen.add(key)
                extra.append(Unit(outcome.unit.query, method, plan.filters_for(method), fallback_for=outcome.unit.method))
        return extra

    def _skipped(self, method: str, reason: str, trace_id: str, fallback_for: Optional[str] = None) -> SearchRun:
        run = SearchRun(method=method, status="skipped", attempts=0, error_type=reason, fallback_for=fallback_for)
        self.sink(trace_id, run)
        return run

    def _result(self, outcomes: List[Outcome], extra: List[Outcome], skipped: List[SearchRun], failed: List[Outcome], started: float,
                trace_id: str) -> RetrievalResult:
        lists: Dict[str, Dict[str, tuple]] = {}
        for outcome in outcomes + extra:
            if outcome.run.status == "ok":
                lists.setdefault(outcome.unit.query.query_id, {})[outcome.unit.method] = outcome.hits
        components = {o.unit.method for o in failed}
        components |= {o.run.dependency for o in outcomes + extra if o.run.dependency}
        runs = tuple(o.run for o in outcomes + extra) + tuple(skipped)
        unavailable = not any(run.status == "ok" for run in runs)
        result = RetrievalResult(lists=lists, runs=runs, degraded=bool(components) or unavailable, failed_components=tuple(sorted(components)),
                                 unavailable=unavailable, elapsed_ms=(self.clock() - started) * 1000)
        logger.info("rag.retrieval trace=%s searches=%d ok=%d failed=%d skipped=%d degraded=%s unavailable=%s hits=%d elapsed_ms=%.1f", trace_id,
                    len(runs), sum(r.status == "ok" for r in runs), sum(r.status in FAILED for r in runs), sum(r.status == "skipped" for r in runs),
                    result.degraded, result.unavailable, sum(r.hit_count for r in runs), result.elapsed_ms)
        return result
