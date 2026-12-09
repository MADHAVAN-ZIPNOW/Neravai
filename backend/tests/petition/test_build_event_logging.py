"""Build events: a 'started' row says what is happening, and 'done' rows carry the real elapsed time (made-up text only)."""
from contextlib import nullcontext
from types import SimpleNamespace

from app.petition.builder import claude_repair, claude_review, pipeline
from app.petition.services import build_service
from tests.petition.builder.sample_petitions import english_document
from tests.petition.builder.test_claude_repair import fake
from tests.petition.builder.test_claude_review import finished


class Ticker:
    """A controlled clock: every reading is 2 seconds after the one before."""
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 2.0
        return self.now


def run_pipeline(**kwargs):
    events = []
    out = pipeline.build_template(english_document(), "t", None, lambda k, l: [], set(), lambda *a: events.append(a), **kwargs)
    return out, events


def test_every_started_event_has_a_message_and_the_stages_are_unchanged():
    _, events = run_pipeline()
    started = [e for e in events if e[1] == "started"]
    assert [e[0] for e in started] == ["segment", "find_facts", "build_template", "verify", "compare"]
    assert all(e[2].strip() for e in started)
    assert [e[0] for e in events if e[1] == "done"] == ["segment", "find_facts", "build_template", "verify", "compare"]


def test_claude_review_started_event_has_a_message():
    run, _ = fake(finished(), finished(), audits=[[]])
    reviewer = lambda s, d, v: claude_review.review(s, d, v, run_query=run)  # noqa: E731
    _, events = run_pipeline(reviewer=reviewer)
    started = next(e for e in events if e[0] == "claude_review" and e[1] == "started")
    assert started[2].strip()


def test_claude_repair_records_the_elapsed_time(monkeypatch):
    monkeypatch.setattr(pipeline, "_clock", Ticker())
    run, _ = fake(finished(text_extra=" Zarvona Street"), finished(), audits=[["Zarvona Street"], []])
    reviewer = lambda s, d, v: claude_review.review(s, d, v, run_query=run)  # noqa: E731
    repairer = lambda s, sections, problems: claude_repair.repair(s, sections, problems, run_query=run)  # noqa: E731
    _, events = run_pipeline(reviewer=reviewer, repairer=repairer)
    started = next(e for e in events if e[0] == "claude_repair" and e[1] == "started")
    done = next(e for e in events if e[0] == "claude_repair" and e[1] == "done")
    assert started[2] and started[3] == 0
    assert done[3] > 0 and done[3] % 2000 == 0  # measured with the controlled clock, not the old hard-coded 0


class FakeRepo:
    def __init__(self, session):
        pass

    def get(self, build_id):
        return SimpleNamespace(source_path="p", source_name="made-up.docx")

    def __getattr__(self, name):  # set_progress, existing_names, finish, set_fingerprints ...
        return lambda *a, **k: set() if name == "existing_names" else None


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def begin(self):
        return nullcontext()


def test_extract_records_the_elapsed_time(monkeypatch):
    events = []
    monkeypatch.setattr(build_service, "_clock", Ticker())
    monkeypatch.setattr(build_service, "BuildRepository", FakeRepo)
    monkeypatch.setattr(build_service, "_event_writer", lambda build_id, factory: lambda *a: events.append(a))
    monkeypatch.setattr(build_service.source_storage, "read", lambda path: b"")
    monkeypatch.setattr(build_service, "extract", lambda data: SimpleNamespace(page_count=1, paras=[1, 2], method="docx"))
    monkeypatch.setattr(build_service, "_register_text", lambda *a: [])
    monkeypatch.setattr(build_service, "_asker", lambda *a: SimpleNamespace(summary=lambda: {}))
    monkeypatch.setattr(build_service, "build_template",
                        lambda *a, **k: SimpleNamespace(document={}, report={"stats": {}}, fingerprints=[]))
    monkeypatch.setattr(build_service, "_apply_notes", lambda *a: None)
    monkeypatch.setattr(build_service, "_archive_if_identical", lambda *a: None)
    monkeypatch.setattr(build_service, "_after_build", lambda *a: None)
    build_service.run_build(1, llm=None, factory=lambda: FakeSession())
    started = next(e for e in events if e[0] == "extract" and e[1] == "started")
    done = next(e for e in events if e[0] == "extract" and e[1] == "done")
    assert started[2].strip() and started[3] == 0
    assert done[3] == 2000
