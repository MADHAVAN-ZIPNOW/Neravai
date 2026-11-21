"""Circuit breaker, error classification and backoff."""
import logging
import random
import threading

import psycopg
import pytest
from psycopg import errors as pg_errors

from app.rag.retrieval.resilience import BreakerRegistry, CircuitBreaker, DependencyFailure, backoff_delay_s, classify_error
from app.rag.settings import RagSettings
from tests.rag_helpers import FakeClock


def breaker(clock=None, failures=3, window=30, open_s=20):
    return CircuitBreaker("dense", failures, window, open_s, clock or FakeClock())


# ---- the breaker ----

def test_it_stays_closed_below_the_threshold_and_opens_at_it():
    b = breaker()
    for _ in range(2):
        b.record_failure("OperationalError")
    assert b.state == "closed" and b.allow()
    b.record_failure("OperationalError")
    assert b.state == "open" and b.times_opened == 1 and not b.allow()


def test_failures_older_than_the_window_do_not_count():
    clock = FakeClock()
    b = breaker(clock, failures=3, window=30)
    b.record_failure()
    b.record_failure()
    clock.advance(31)  # the first two are now outside the window
    b.record_failure()
    assert b.state == "closed"
    b.record_failure()
    b.record_failure()
    assert b.state == "open"


def test_an_open_breaker_refuses_until_the_cool_down_then_lets_one_probe_through():
    clock = FakeClock()
    b = breaker(clock, failures=1, open_s=20)
    b.record_failure()
    clock.advance(19.9)
    assert not b.allow() and b.state == "open"
    clock.advance(0.2)
    assert b.allow() and b.state == "half_open"  # the probe
    assert not b.allow() and not b.allow()  # nobody else while the probe is in flight


def test_a_successful_probe_closes_the_breaker_and_forgets_old_failures():
    clock = FakeClock()
    b = breaker(clock, failures=2, open_s=10)
    b.record_failure()
    b.record_failure()
    clock.advance(11)
    assert b.allow()
    b.record_success()
    assert b.state == "closed" and b.allow() and b.allow()
    b.record_failure()  # one failure is not enough again: the count started over
    assert b.state == "closed"


def test_a_failed_probe_reopens_it_with_a_fresh_cool_down():
    clock = FakeClock()
    b = breaker(clock, failures=1, open_s=10)
    b.record_failure()
    clock.advance(11)
    assert b.allow()
    b.record_failure("timeout")
    assert b.state == "open" and b.times_opened == 2
    clock.advance(9)
    assert not b.allow()  # the cool-down restarted at the failed probe
    clock.advance(2)
    assert b.allow()


def test_a_neutral_result_frees_the_probe_slot_without_changing_state():
    clock = FakeClock()
    b = breaker(clock, failures=1, open_s=10)
    b.record_failure()
    clock.advance(11)
    assert b.allow() and not b.allow()
    b.record_neutral()
    assert b.state == "half_open" and b.allow()  # another probe may go


def test_late_results_while_open_change_nothing():
    clock = FakeClock()
    b = breaker(clock, failures=1)
    b.record_failure()
    b.record_success()
    b.record_failure()
    assert b.state == "open" and b.times_opened == 1


def test_state_changes_are_logged_with_the_reason_only(caplog):
    with caplog.at_level(logging.WARNING, logger="rag.breaker"):
        b = breaker(failures=1)
        b.record_failure("OperationalError")
    line = caplog.records[0].getMessage()
    assert "name=dense" in line and "closed->open" in line and "OperationalError" in line


def test_many_threads_failing_at_once_open_it_exactly_once():
    b = breaker(failures=5, window=60)
    barrier = threading.Barrier(20)

    def hammer():
        barrier.wait()
        for _ in range(10):
            b.record_failure("x")
            b.allow()
    threads = [threading.Thread(target=hammer) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert b.state == "open" and b.times_opened == 1


def test_the_registry_makes_one_breaker_per_name_with_the_settings_and_keeps_it():
    clock = FakeClock()
    registry = BreakerRegistry(RagSettings(breaker_failures=2, breaker_window_s=10, breaker_open_s=5), clock=clock)
    a, b = registry.get("dense"), registry.get("bm25")
    assert a is registry.get("dense") and a is not b
    a.record_failure()
    a.record_failure()
    assert registry.states() == {"dense": "open", "bm25": "closed"}
    clock.advance(6)
    assert a.allow()  # the registry's breakers use its clock and its settings


# ---- error classification ----

@pytest.mark.parametrize("error, kind", [
    (pg_errors.QueryCanceled("canceled by statement timeout"), "timeout"),
    (TimeoutError("socket"), "timeout"),
    (pg_errors.DeadlockDetected("deadlock"), "transient"),
    (pg_errors.SerializationFailure("serialization"), "transient"),
    (psycopg.OperationalError("connection refused"), "transient"),
    (psycopg.InterfaceError("connection already closed"), "transient"),
    (ConnectionResetError("reset"), "transient"),
    (pg_errors.SyntaxError("bad sql"), "permanent"),
    (pg_errors.ReadOnlySqlTransaction("read only"), "permanent"),
    (ValueError("bug"), "permanent"),
    (RuntimeError("model crashed"), "permanent"),
    (DependencyFailure("embedding", "RuntimeError"), "permanent"),
])
def test_errors_are_classified_so_only_transient_ones_are_retried(error, kind):
    assert classify_error(error) == kind


def test_a_cancelled_query_is_a_timeout_even_though_it_is_also_an_operational_error():
    error = pg_errors.QueryCanceled("x")
    assert isinstance(error, psycopg.OperationalError) and classify_error(error) == "timeout"


# ---- backoff ----

def test_backoff_is_exponential_with_full_jitter():
    rng = random.Random(7)
    for failed, ceiling_ms in ((1, 50), (2, 100), (3, 200), (4, 400)):
        delays = [backoff_delay_s(failed, 50, rng) for _ in range(300)]
        assert all(0 <= d <= ceiling_ms / 1000 for d in delays)
        assert max(delays) > 0.8 * ceiling_ms / 1000 and min(delays) < 0.2 * ceiling_ms / 1000  # it really spreads over the range


def test_backoff_is_repeatable_with_a_seeded_generator_and_varies_without_one():
    assert backoff_delay_s(2, 50, random.Random(3)) == backoff_delay_s(2, 50, random.Random(3))
    assert len({backoff_delay_s(2, 50) for _ in range(20)}) > 1
