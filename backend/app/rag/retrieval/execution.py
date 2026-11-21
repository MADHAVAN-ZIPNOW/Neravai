"""Runs a wave of searches at the same time, each with its own timeout, retries and circuit breaker.

Per search (in a worker thread, on its own read-only connection):
  breaker open?    -> skipped at once, status circuit_open (nothing is sent to the database)
  try the search   -> Postgres itself cancels the statement when the time is up (statement_timeout)
  failed?          -> a transient error (lost connection, deadlock) is retried after an exponential, jittered wait while time remains;
                      a timeout or a permanent error is not retried
  the breaker is told how it went (a failure on a dependency that is not the search's own, e.g. the embedding model, is neutral for it)
The collector (one thread) enforces the per-search limit and the global deadline from outside: a search still running at its limit is
reported as a timeout and its late result is discarded (the worker thread cannot be killed; the database cancels its query).
Runs hold codes and numbers only. Query text is never logged.
"""
import logging
import random
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from app.rag.models import PlannedQuery, SearchRun
from app.rag.retrieval.connections import ConnectionProvider, prepare_connection
from app.rag.retrieval.resilience import BreakerRegistry, DependencyFailure, backoff_delay_s, classify_error
from app.rag.retrieval.retrievers import QueryVector, Retriever
from app.rag.settings import RagSettings
from app.search.filters import SearchFilters

logger = logging.getLogger("rag.retrieval")
MIN_RETRY_WINDOW_S = 0.02  # no retry unless at least this much time is left after the wait
FAILED = ("timeout", "error", "circuit_open")


@dataclass(frozen=True)
class Unit:
    """One search to run: a query, a method and the filters that method must use."""
    query: PlannedQuery
    method: str
    filters: SearchFilters
    fallback_for: Optional[str] = None


@dataclass(frozen=True)
class Outcome:
    unit: Unit
    run: SearchRun
    hits: Tuple[dict, ...] = ()


def log_run(trace_id: str, run: SearchRun) -> None:
    logger.info("rag.search trace=%s method=%s status=%s latency_ms=%.1f hits=%d attempts=%d error=%s dependency=%s breaker=%s fallback_for=%s",
                trace_id, run.method, run.status, run.latency_ms, run.hit_count, run.attempts, run.error_type, run.dependency,
                run.breaker_state, run.fallback_for)


class SearchExecutor:
    def __init__(self, retrievers: Mapping[str, Retriever], settings: RagSettings, connections: ConnectionProvider, breakers: BreakerRegistry,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 rng: Optional[random.Random] = None, poll_s: float = 0.005,
                 sink: Callable[[str, SearchRun], None] = log_run) -> None:
        self.retrievers, self.settings, self.connections, self.breakers = retrievers, settings, connections, breakers
        self.clock, self.sleep, self.rng, self.poll_s, self.sink = clock, sleep, rng or random.Random(), poll_s, sink

    @property
    def per_search_s(self) -> float:
        return self.settings.search_timeout_ms / 1000.0

    def execute(self, units: List[Unit], vectors: Dict[str, QueryVector], top_k: int, deadline: float, trace_id: str) -> List[Outcome]:
        """Run all units at once; returns one Outcome per unit, in order. Never raises for a failing search."""
        if not units:
            return []
        pool = ThreadPoolExecutor(max_workers=len(units), thread_name_prefix="rag-search")
        futures: Dict[Future, Tuple[Unit, threading.Event, dict]] = {}
        results: Dict[Future, Outcome] = {}
        try:
            for unit in units:
                abandoned, box = threading.Event(), {"submitted": self.clock()}
                future = pool.submit(self._run_unit, unit, vectors[unit.query.query_id], top_k, deadline, abandoned, box)
                futures[future] = (unit, abandoned, box)
            pending = set(futures)
            while pending:
                done, pending = wait(pending, timeout=self.poll_s, return_when=FIRST_COMPLETED)
                for future in done:
                    results[future] = self._collect(future, futures[future][0])
                    self.sink(trace_id, results[future].run)
                now = self.clock()
                for future in list(pending):
                    unit, abandoned, box = futures[future]
                    started = box.get("started", box["submitted"])
                    if now >= min(started + self.per_search_s, deadline):
                        abandoned.set()  # the worker's late result, if any, is discarded
                        pending.discard(future)
                        results[future] = self._timed_out(unit, started, now, box.get("attempts", 1))
                        self.sink(trace_id, results[future].run)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)  # do not wait for a stuck search: the database cancels its statement
        return [results[future] for future in futures]

    def _collect(self, future: Future, unit: Unit) -> Outcome:
        try:
            return future.result()
        except Exception as error:  # noqa: BLE001 - a bug in a worker must not take the request down
            return Outcome(unit, SearchRun(method=unit.method, status="error", error_type=type(error).__name__, fallback_for=unit.fallback_for))

    def _timed_out(self, unit: Unit, started: float, now: float, attempts: int) -> Outcome:
        breaker = self.breakers.get(unit.method)
        breaker.record_failure("timeout")
        run = SearchRun(method=unit.method, status="timeout", latency_ms=(now - started) * 1000, attempts=attempts, error_type="SearchTimeout",
                        breaker_state=breaker.state, fallback_for=unit.fallback_for)
        return Outcome(unit, run)

    def _run_unit(self, unit: Unit, vector: QueryVector, top_k: int, deadline: float, abandoned: threading.Event, box: dict) -> Outcome:
        started = box["started"] = self.clock()
        limit = min(started + self.per_search_s, deadline)
        breaker = self.breakers.get(unit.method)

        def finish(status: str, hits: Tuple[dict, ...] = (), attempts: int = 1, error: Optional[str] = None, dependency: Optional[str] = None) -> Outcome:
            run = SearchRun(method=unit.method, status=status, latency_ms=(self.clock() - started) * 1000, hit_count=len(hits), attempts=attempts,
                            error_type=error, breaker_state=breaker.state, fallback_for=unit.fallback_for, dependency=dependency)
            return Outcome(unit, run, hits)

        if not breaker.allow():
            return finish("circuit_open", attempts=0)
        retriever, attempts = self.retrievers[unit.method], 0
        while True:
            attempts += 1
            box["attempts"] = attempts
            remaining_ms = (limit - self.clock()) * 1000
            if remaining_ms < 1:
                self._note(breaker, abandoned, "timeout")
                return finish("timeout", attempts=attempts, error="SearchTimeout")
            try:
                with self.connections.connection() as conn:
                    prepare_connection(conn, remaining_ms)
                    hits = tuple(retriever.search(conn, unit.query.text, unit.filters, top_k, vector))
                if not abandoned.is_set():
                    breaker.record_success()
                return finish("ok", hits, attempts)
            except DependencyFailure as failure:  # the embedding model, not this search method, is what failed
                if not abandoned.is_set():
                    breaker.record_neutral()
                return finish("error", attempts=attempts, error=failure.error_type, dependency=failure.dependency)
            except Exception as error:  # noqa: BLE001 - classified below; only the type name is kept
                kind = classify_error(error)
                if kind == "transient" and attempts <= self.settings.retry_max and not abandoned.is_set():
                    wait_s = backoff_delay_s(attempts, self.settings.retry_base_ms, self.rng)
                    if self.clock() + wait_s < limit - MIN_RETRY_WINDOW_S:
                        self.sleep(wait_s)
                        continue
                self._note(breaker, abandoned, kind)
                return finish("timeout" if kind == "timeout" else "error", attempts=attempts, error=type(error).__name__)

    @staticmethod
    def _note(breaker, abandoned: threading.Event, kind: str) -> None:
        if not abandoned.is_set():
            breaker.record_failure(kind)
