"""Usage events: the right row is written, and a failing database never breaks the caller."""
from pathlib import Path

from app.db import usage_repo


class FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params):
        assert sql.startswith("INSERT INTO usage_events")
        self.rows.append(params)


def fake_db(rows):
    from contextlib import contextmanager

    @contextmanager
    def _db():
        yield FakeConn(rows)

    return _db


def test_record_event_writes_fixed_label_and_feature(monkeypatch):
    rows = []
    monkeypatch.setattr(usage_repo, "db", fake_db(rows))
    usage_repo.record_event("alice", "question_asked")
    assert rows == [("alice", "question_asked", "qa", None, "Asked a question")]


def test_record_event_keeps_voice_duration(monkeypatch):
    rows = []
    monkeypatch.setattr(usage_repo, "db", fake_db(rows))
    usage_repo.record_event("alice", "voice_session", duration_seconds=90)
    assert rows[0][2:4] == ("voice", 90)


def test_unknown_event_type_is_ignored(monkeypatch):
    rows = []
    monkeypatch.setattr(usage_repo, "db", fake_db(rows))
    usage_repo.record_event("alice", "something_else")
    assert rows == []


def test_database_failure_is_swallowed(monkeypatch):
    def broken():
        raise RuntimeError("database is down")

    monkeypatch.setattr(usage_repo, "db", broken)
    usage_repo.record_event("alice", "question_asked")  # must not raise


def test_every_event_type_has_a_feature_and_label():
    assert set(usage_repo.EVENT_FEATURE) == set(usage_repo.LABELS)


def test_migration_allows_the_same_event_types_and_features():
    text = (Path(__file__).parents[1] / "alembic" / "versions" / "0013_usage_events.py").read_text(encoding="utf-8")
    for event_type, feature in usage_repo.EVENT_FEATURE.items():
        assert f"'{event_type}'" in text and f"'{feature}'" in text
