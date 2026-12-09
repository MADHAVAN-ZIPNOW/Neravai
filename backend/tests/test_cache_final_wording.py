"""The cached answer is the FINAL answer: Claude's wording step runs inside RagService.answer before the cache write, so a repeated question is served from the
cache with no retrieval, no generation and no wording call; a wording that fell back, or failed, is returned but never cached."""
import pytest

from app.api import rag_answers
from app.api.auth import USERS
from app.api.main import app
from app.rag.cache import keys as keys_module
from app.rag.cache.keys import KeyBuilder
from app.rag.cache.manager import LIVE_MANAGERS
from app.rag.metrics import METRICS
from app.rag.models import RagRequest
from tests.a6_helpers import SECRET_QUESTION, FakeDb, build, cache_config, keys_for, user
from tests.asgi_client import Client
from tests.test_cache_lifecycle import World
from tests.test_rag_api import ADMIN, basic

REQUEST = RagRequest(question=SECRET_QUESTION)


@pytest.fixture(autouse=True)
def isolated():
    LIVE_MANAGERS.clear()
    yield
    LIVE_MANAGERS.clear()


class Writer:
    """A stand-in for Claude's wording step. `fallback` makes it return the code-built text (no [n] markers), as the real one does when Claude is unavailable."""

    def __init__(self, cacheable=True, error=None):
        self.calls, self.cacheable, self.error = 0, cacheable, error

    def __call__(self, answer):
        self.calls += 1
        if self.error:
            raise self.error
        return answer.model_copy(update={"answer": f"FINAL WORDING #{self.calls} [1]"}), self.cacheable


@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_the_final_wording_is_what_is_cached_and_a_hit_makes_no_wording_call(backend):
    w = World(backend)
    writer = Writer()
    first = w.svc.answer(REQUEST, user(), finalize=writer)
    assert first.answer == "FINAL WORDING #1 [1]" and writer.calls == 1 and w.entries("answer") == 1
    second = w.svc.answer(REQUEST, user(), finalize=writer)
    assert second.answer == "FINAL WORDING #1 [1]" and writer.calls == 1  # the cached, finished answer: the wording step did not run again
    assert w.lookups("hit") == 1 and len(w.llm.calls) == 1 and w.db.searches == 1
    assert second.model_dump(exclude={"trace_id", "from_cache"}) == first.model_dump(exclude={"trace_id", "from_cache"}) and second.trace_id != first.trace_id


def test_without_a_finalizer_nothing_changes():
    w = World("memory")
    first, second = w.ask(), w.ask()
    assert "FINAL" not in (first.answer or "") and w.lookups("hit") == 1 and second.answer == first.answer


@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_a_fallback_wording_is_returned_but_never_cached(backend):
    w = World(backend)
    writer = Writer(cacheable=False)
    assert w.svc.answer(REQUEST, user(), finalize=writer).answer == "FINAL WORDING #1 [1]" and w.entries("answer") == 0
    assert w.svc.answer(REQUEST, user(), finalize=writer).answer == "FINAL WORDING #2 [1]"  # computed and worded again: Claude may be back
    assert w.lookups("hit") == 0 and writer.calls == 2


def test_a_failing_wording_step_never_fails_the_request_and_is_never_cached(caplog):
    w = World("memory")
    writer = Writer(error=ConnectionError("claude down with secret-address"))
    answer = w.svc.answer(REQUEST, user(), finalize=writer)
    assert answer.status == "answered" and answer.answer and "FINAL" not in answer.answer  # the verified answer, as the pipeline built it
    assert w.entries("answer") == 0 and "secret-address" not in caplog.text and "finalize_failed" in caplog.text


def test_the_wording_step_runs_for_the_retrieval_cache_hit_too():
    w = World("memory", ops={"answer_cache_enabled": False})  # only the retrieval cache: the wording still runs on every request (nothing final is stored)
    writer = Writer()
    w.svc.answer(REQUEST, user(), finalize=writer)
    w.svc.answer(REQUEST, user(), finalize=writer)
    assert writer.calls == 2 and w.lookups("hit", "query") == 1 and w.db.searches == 1


# ---- the HTTP endpoint ------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch):
    config = cache_config(endpoint_enabled=True, llm_provider="claude")
    svc = build(FakeDb(), config=config, metrics=METRICS)
    app.dependency_overrides[rag_answers.get_settings] = lambda: config
    app.dependency_overrides[rag_answers.get_service] = lambda: svc
    METRICS.reset()
    yield svc
    app.dependency_overrides.clear()


def test_through_the_endpoint_two_identical_requests_make_one_wording_call(api, monkeypatch):
    calls = []

    def fake_rewrite(question, answer, model, effort, run_query=None):
        calls.append(question)
        return answer.model_copy(update={"answer": f"Claude wording {len(calls)} [1]"})
    monkeypatch.setattr(rag_answers, "rewrite", fake_rewrite)
    client = Client(app)
    first = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    second = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    assert first["answer"] == second["answer"] == "Claude wording 1 [1]" and len(calls) == 1
    assert first["trace_id"] != second["trace_id"]


def test_through_the_endpoint_a_fallback_without_markers_is_not_cached(api, monkeypatch):
    calls = []

    def fallback_rewrite(question, answer, model, effort, run_query=None):
        calls.append(1)
        return answer.model_copy(update={"answer": "plain code-built text without any source marker"})
    monkeypatch.setattr(rag_answers, "rewrite", fallback_rewrite)
    client = Client(app)
    for _ in range(2):
        assert client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).status_code == 200
    assert len(calls) == 2 and api.cache.stores["answer"].stats()["entries"] == 0


def test_the_wording_rule_wants_claudes_source_markers():
    from app.rag.settings import RagSettings
    assert rag_answers.CITATION_MARKER.search("a fact [1]") and rag_answers.CITATION_MARKER.search("[2][3]")
    assert not rag_answers.CITATION_MARKER.search("no markers here") and not rag_answers.CITATION_MARKER.search("[a]")


# ---- the key ----------------------------------------------------------------------------------------------------------------------------

def test_the_cache_format_marks_the_new_shape_and_the_wording_mode_is_part_of_the_key(monkeypatch):
    assert keys_module.CACHE_FORMAT == "a6.2"
    config = cache_config()
    builder = KeyBuilder(config, secret=b"k" * 32, prompts={}, embedding_tag=lambda: "t", policy=lambda: "p")
    monkeypatch.delenv("RAG_CLAUDE_WRITES_ANSWER", raising=False)
    on = builder.key_for("answer", REQUEST, user(), "english", "live").key
    assert builder.configuration()["answer_wording"] is True and builder.configuration()["format"] == "a6.2"
    monkeypatch.setenv("RAG_CLAUDE_WRITES_ANSWER", "false")
    off = builder.key_for("answer", REQUEST, user(), "english", "live").key
    assert builder.configuration()["answer_wording"] is False and on != off  # a different wording mode can never serve this one's entry


def test_with_the_wording_step_switched_off_on_purpose_the_code_built_answer_is_cached(api, monkeypatch):
    monkeypatch.setenv("RAG_CLAUDE_WRITES_ANSWER", "false")  # the real rewrite() runs, makes no model call, and returns the code-built text without markers
    client = Client(app)
    first = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    second = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    assert first["status"] == "answered" and "[1]" not in first["answer"] and second["answer"] == first["answer"]
    assert api.cache.stores["answer"].stats()["entries"] == 1


# ---- the admin endpoints see every model's service --------------------------------------------------------------------------------------

def two_model_services(backend, monkeypatch):
    first = World(backend)
    second = World(backend, db=first.db, client=first.client)
    monkeypatch.setitem(rag_answers._services, "sonnet", second.svc)
    app.dependency_overrides[rag_answers.get_settings] = lambda: first.config.model_copy(update={"endpoint_enabled": True})
    app.dependency_overrides[rag_answers.get_service] = lambda: first.svc
    return first, second


@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_the_cache_state_and_invalidation_cover_every_models_service(backend, monkeypatch):
    first, second = two_model_services(backend, monkeypatch)
    try:
        first.ask()
        second.ask(who=user(name="bala"))  # a different user, so the redis backend holds two entries too
        client = Client(app)
        state = client.get("/api/v1/rag/cache", headers=basic(ADMIN)).json()
        assert state["enabled"] and state["services"] == 2
        assert state["caches"]["answer"]["backend"] == backend
        entries = state["caches"]["answer"]["entries"]
        assert entries == 2 and state["caches"]["answer"]["max_entries"] == 1000  # memory: one entry in each service, summed; redis: the two entries of the one shared store, counted once
        removed = client.post("/api/v1/rag/cache/invalidate", json={"cache": "answer"}, headers=basic(ADMIN)).json()
        assert removed["enabled"] and removed["invalidated"] == {"answer": 2} and "errors" not in removed  # the shared redis store is invalidated once, not once per service
        assert client.get("/api/v1/rag/cache", headers=basic(ADMIN)).json()["caches"]["answer"]["entries"] == 0
    finally:
        app.dependency_overrides.clear()


def test_the_admin_invalidation_reports_a_redis_error_without_failing_and_still_clears_the_others(monkeypatch):
    from tests.redis_fakes import BrokenRedis
    first, second = two_model_services("memory", monkeypatch)
    second_redis = World("redis")
    monkeypatch.setitem(rag_answers._services, "haiku", second_redis.svc)
    try:
        first.ask()
        second_redis.ask()
        for store in second_redis.manager.stores.values():
            store.client = BrokenRedis()
        body = Client(app).post("/api/v1/rag/cache/invalidate", json={}, headers=basic(ADMIN)).json()
        assert body["errors"] == ["ConnectionError"] and body["invalidated"]["answer"] == 1  # the memory services were still cleared
        assert first.entries("answer") == 0
    finally:
        app.dependency_overrides.clear()


# ---- the log ----------------------------------------------------------------------------------------------------------------------------

def test_every_request_logs_its_cache_outcome_in_one_plain_line_with_codes_only(caplog):
    import logging
    w = World("memory")
    with caplog.at_level(logging.INFO, logger="rag.service"):
        miss, hit = w.ask(), w.ask()
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("rag.cache request")]
    assert len(lines) == 2 and "outcome=miss" in lines[0] and f"trace={miss.trace_id}" in lines[0] and "outcome=hit" in lines[1] and f"trace={hit.trace_id}" in lines[1]
    assert all("status=answered" in line for line in lines) and not any(secret in " ".join(lines) for secret in ("Zephyrine", "Brontide"))


def test_nothing_is_logged_while_the_caches_are_off():
    import logging
    w = World("memory", ops={"cache_enabled": False})
    logger = logging.getLogger("rag.service")
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logger.addHandler(handler)
    try:
        w.ask()
    finally:
        logger.removeHandler(handler)
    assert not any(r.getMessage().startswith("rag.cache request") for r in records)


# ---- the screen marker --------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_only_an_answer_served_from_the_cache_is_marked_from_cache(backend):
    w = World(backend)
    fresh, cached, again = w.ask(), w.ask(), w.ask()
    assert fresh.from_cache is False and cached.from_cache is True and again.from_cache is True
    assert w.lookups("hit") == 2 and len(w.llm.calls) == 1


def test_a_refusal_or_an_uncached_answer_is_never_marked():
    w = World("memory", ops={"cache_enabled": False})
    assert w.ask().from_cache is False and w.ask().from_cache is False  # no cache: always fresh


def test_through_the_endpoint_the_flag_is_false_then_true_and_the_cached_entry_never_stores_true(api, monkeypatch):
    monkeypatch.setattr(rag_answers, "rewrite", lambda question, answer, model, effort, run_query=None: answer)
    client = Client(app)
    first = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    second = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    third = client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(ADMIN)).json()
    assert [first["from_cache"], second["from_cache"], third["from_cache"]] == [False, True, True]  # stored as False, set on every hit
