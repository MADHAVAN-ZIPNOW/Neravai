"""Circuit breaker, error classification and retry backoff for retrieval. Pure, thread-safe where it matters, clocks and random injectable.

A breaker protects one dependency (one retriever, or the embedding model): after `failures` failures within `window_s` seconds it opens and
calls are skipped at once (no waiting, no load on a struggling dependency); after `open_s` seconds it lets exactly one probe call through
(half-open): success closes it, failure re-opens it. Only error type names and states are logged, never text.
"""
import logging
import random
import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, Optional

import psycopg
from psycopg import errors as pg_errors

from app.rag.settings import RagSettings

logger = logging.getLogger("rag.breaker")


class DependencyFailure(Exception):
    """A search could not run because a shared dependency failed (for example the embedding model). Counted against that dependency's
    breaker, not against the search method that happened to need it."""

    def __init__(self, dependency: str, error_type: str) -> None:
        super().__init__(f"{dependency} failed: {error_type}")
        self.dependency, self.error_type = dependency, error_type


class CircuitBreaker:
    def __init__(self, name: str, failures: int, window_s: float, open_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.name, self.threshold, self.window_s, self.open_s, self.clock = name, failures, window_s, open_s, clock
        self._lock = threading.Lock()
        self._failures: Deque[float] = deque()
        self._state = "closed"
        self._opened_at = 0.0
        self._probe_in_flight = False
        self.times_opened = 0

    @property
    def state(self) -> str:
        """closed, open or half_open (an open breaker whose cool-down has passed only becomes half_open when a call asks to go through)."""
        return self._state

    def allow(self) -> bool:
        """May a call go through now? In half-open state exactly one probe is allowed at a time."""
        with self._lock:
            now = self.clock()
            if self._state == "closed":
                return True
            if self._state == "open":
                if now - self._opened_at < self.open_s:
                    return False
                self._transition("half_open", "cool_down_over")
            if self._probe_in_flight:
                return False
            self._probe_in_flight = True
            return True

    def record_success(self) -> None:
        with self._lock:
            if self._state == "half_open":
                self._failures.clear()
                self._probe_in_flight = False
                self._transition("closed", "probe_succeeded")

    def record_failure(self, reason: str = "error") -> None:
        with self._lock:
            now = self.clock()
            if self._state == "half_open":
                self._open(now, f"probe_failed:{reason}")
            elif self._state == "closed":
                self._failures.append(now)
                while self._failures and now - self._failures[0] > self.window_s:
                    self._failures.popleft()
                if len(self._failures) >= self.threshold:
                    self._open(now, f"{len(self._failures)}_failures:{reason}")

    def record_neutral(self) -> None:
        """The call did not test this dependency (another dependency failed): free the half-open probe slot, change nothing else."""
        with self._lock:
            self._probe_in_flight = False

    def _open(self, now: float, reason: str) -> None:
        self._opened_at = now
        self._failures.clear()
        self._probe_in_flight = False
        self.times_opened += 1
        self._transition("open", reason)

    def _transition(self, new_state: str, reason: str) -> None:
        old, self._state = self._state, new_state
        logger.warning("rag.breaker name=%s %s->%s reason=%s", self.name, old, new_state, reason)


class BreakerRegistry:
    """One breaker per dependency, created on first use and kept for the life of the process (so state survives from request to request)."""

    def __init__(self, settings: RagSettings, clock: Callable[[], float] = time.monotonic) -> None:
        self.settings, self.clock = settings, clock
        self._lock = threading.Lock()
        self._breakers: Dict[str, CircuitBreaker] = {}

    def get(self, name: str) -> CircuitBreaker:
        with self._lock:
            if name not in self._breakers:
                s = self.settings
                self._breakers[name] = CircuitBreaker(name, s.breaker_failures, s.breaker_window_s, s.breaker_open_s, self.clock)
            return self._breakers[name]

    def states(self) -> Dict[str, str]:
        with self._lock:
            return {name: breaker.state for name, breaker in self._breakers.items()}


def classify_error(error: BaseException) -> str:
    """'timeout' (the time ran out or Postgres cancelled the statement: never retried), 'transient' (worth one more try: lost connection,
    deadlock) or 'permanent' (a bug or a refusal: retrying cannot help). Order matters: a cancelled query is also an OperationalError."""
    if isinstance(error, (pg_errors.QueryCanceled, TimeoutError)):
        return "timeout"
    if isinstance(error, (pg_errors.DeadlockDetected, pg_errors.SerializationFailure, psycopg.OperationalError, psycopg.InterfaceError,
                          ConnectionError)):
        return "transient"
    return "permanent"


def backoff_delay_s(failed_attempts: int, base_ms: int, rng: Optional[random.Random] = None) -> float:
    """Exponential backoff with full jitter: a random wait between 0 and base x 2^(failed_attempts - 1) milliseconds, so many callers that
    failed together do not all come back at the same moment."""
    ceiling_ms = base_ms * (2 ** (failed_attempts - 1))
    return (rng or random).uniform(0, ceiling_ms) / 1000.0
