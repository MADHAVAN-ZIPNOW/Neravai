import threading
from contextlib import contextmanager

import pytest

from app.services import pipeline_control as pc
from app.services.job_actions import ActionError


@contextmanager
def fake_db():
    yield None


@pytest.fixture(autouse=True)
def quiet_environment(monkeypatch):
    monkeypatch.setattr(pc.os.path, "isdir", lambda path: True)
    monkeypatch.setattr(pc, "db", fake_db)
    monkeypatch.setattr(pc, "unfinished_job_count", lambda conn: 0)
    monkeypatch.setattr(pc, "audit", lambda *args, **kwargs: audits.append(args))
    audits.clear()
    pc._loader.update(running=False, total=0, copied=0, failed=0)
    yield
    if pc._loader_thread is not None:
        pc._loader_thread.join(timeout=5)


audits: list = []


def test_load_returns_at_once_and_copies_every_file_in_the_background(monkeypatch):
    gate = threading.Event()
    copied = []

    def slow_copy(rel_path):
        gate.wait(timeout=5)  # the request must have returned before any copy finishes
        copied.append(rel_path)

    monkeypatch.setattr(pc, "not_yet_loaded", lambda: [f"case/{n}.pdf" for n in range(10)])
    monkeypatch.setattr(pc, "copy_to_incoming", slow_copy)
    result = pc.load_batch(6, "admin")
    assert result == {"copied": 6, "failed": 0, "remaining": 4, "background": True}
    assert copied == [] and pc.loader_status()["running"] is True
    gate.set()
    pc._loader_thread.join(timeout=5)
    assert sorted(copied) == [f"case/{n}.pdf" for n in range(6)]
    assert pc.loader_status() == {"running": False, "total": 6, "copied": 6, "failed": 0}
    assert audits and audits[0][2] == "pipeline_load_batch"


def test_a_file_that_cannot_be_copied_is_counted_not_fatal(monkeypatch):
    def flaky(rel_path):
        if rel_path.endswith("2.pdf"):
            raise OSError("share hiccup")

    monkeypatch.setattr(pc, "not_yet_loaded", lambda: [f"{n}.pdf" for n in range(5)])
    monkeypatch.setattr(pc, "copy_to_incoming", flaky)
    pc.load_batch(5, "admin")
    pc._loader_thread.join(timeout=5)
    assert pc.loader_status() == {"running": False, "total": 5, "copied": 4, "failed": 1}


def test_a_second_load_is_refused_while_the_first_is_still_copying(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(pc, "not_yet_loaded", lambda: ["a.pdf", "b.pdf"])
    monkeypatch.setattr(pc, "copy_to_incoming", lambda rel: gate.wait(timeout=5))
    pc.load_batch(2, "admin")
    with pytest.raises(ActionError) as error:
        pc.load_batch(2, "admin")
    assert "still copying" in str(error.value) and error.value.status_code == 409
    gate.set()
    pc._loader_thread.join(timeout=5)
    pc.load_batch(1, "admin")  # allowed again once the first one has finished
    pc._loader_thread.join(timeout=5)
