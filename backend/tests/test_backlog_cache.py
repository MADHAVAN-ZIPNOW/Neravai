import threading
import time

from app.services import pipeline_control as pc


def reset(monkeypatch):
    pc._cache.clear()
    if pc._refresh_lock.locked():
        pc._refresh_lock.release()


def test_first_call_computes_then_fresh_answers_come_from_the_cache(monkeypatch):
    reset(monkeypatch)
    calls = []
    monkeypatch.setattr(pc, "compute_backlog", lambda: calls.append(1) or {"remaining": len(calls)})
    assert pc.backlog() == {"remaining": 1}
    assert pc.backlog() == {"remaining": 1} and len(calls) == 1


def test_an_old_answer_is_returned_at_once_while_a_fresh_one_is_computed_in_the_background(monkeypatch):
    reset(monkeypatch)
    gate = threading.Event()
    state = {"n": 0}

    def slow_compute():
        state["n"] += 1
        if state["n"] > 1:
            gate.wait(timeout=5)  # the refresh is slow: the page must not wait for it
        return {"remaining": state["n"]}

    monkeypatch.setattr(pc, "compute_backlog", slow_compute)
    assert pc.backlog() == {"remaining": 1}
    pc._cache["backlog"] = (time.monotonic() - pc.CACHE_SECONDS - 1, pc._cache["backlog"][1])  # now stale
    started = time.monotonic()
    assert pc.backlog() == {"remaining": 1}  # old value, immediately
    assert time.monotonic() - started < 1
    assert pc.backlog() == {"remaining": 1}  # a second tab asks: still no second refresh started
    gate.set()
    for _ in range(50):
        if not pc._refresh_lock.locked():
            break
        time.sleep(0.05)
    assert state["n"] == 2 and pc.backlog() == {"remaining": 2}  # the background refresh landed
