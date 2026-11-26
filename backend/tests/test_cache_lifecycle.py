"""Document lifecycle -> cache invalidation, on the memory backend and on the (fake) Redis backend: deleting a document, activating a new or older version,
start fresh and permission changes drop exactly the entries that depend on them, in every API worker that shares the Redis, without ever failing the
document operation, and without touching unrelated entries or any other Redis key."""
import gc
import logging
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app.rag.cache import lifecycle
from app.rag.cache.answer_cache import NAME
from app.rag.cache.keys import SECRET_ENV, access_policy_fingerprint
from app.rag.cache.manager import LIVE_MANAGERS, CacheManager
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.cache.sealing import seal
from app.rag.cache.store import EntryMeta
from app.rag.metrics import RagMetrics
from app.search.access import AccessScope
from tests.a6_helpers import GOOD, FakeDb, ask, build, cache_config, keys_for, user
from tests.rag_answer_helpers import FakeLlm
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis

GOOD_SECRET = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
BACKENDS = ["memory", "redis"]


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    LIVE_MANAGERS.clear()
    monkeypatch.setenv(SECRET_ENV, GOOD_SECRET)  # a valid stable secret: the Redis backend is allowed
    yield
    LIVE_MANAGERS.clear()


class World:
    """One API worker (service + manager + metrics) on a database and, for redis, on a Redis shared with other workers."""

    def __init__(self, backend, db=None, client=None, ops=None, keys=None):
        self.backend = backend
        self.client = client if client is not None or backend == "memory" else FakeRedis(Clock())
        self.db = db or FakeDb()
        self.config = cache_config(ops={"cache_backend": backend, **(ops or {})})
        self.metrics = RagMetrics()
        stores = None
        if backend == "redis":
            c = self.config.ops
            stores = {name: RedisCacheStore(self.client, name, c.cache_max_entries, c.cache_ttl_seconds, clock=self.client.clock) for name in ("query", "answer")}
        self.manager = CacheManager(self.config, self.metrics, keys=keys or keys_for(self.config), live_state=self.db, checker=self.db, stores=stores)
        self.llm = FakeLlm(GOOD)
        self.svc = build(self.db, llm=self.llm, config=self.config, metrics=self.metrics, manager=self.manager)

    def ask(self, **kwargs):
        return ask(self.svc, **kwargs)

    def entries(self, name=NAME):
        return len(self.manager.stores[name])

    def lookups(self, outcome, cache=NAME):
        return self.metrics.registry.value("rag_cache_lookups_total", cache=cache, outcome=outcome)

    def freeze_state(self):
        """Make the live-version fingerprint blind to changes, so only explicit invalidation (or revalidation) can notice them."""
        frozen = self.db.fingerprint()
        self.db.fingerprint = lambda: frozen


def unrelated_entry(world, document_id=7, name=NAME, key="unrelated-key"):
    world.manager.stores[name].put(key, seal(b"k" * 32, b"x"), EntryMeta(status="answered", document_ids=(document_id,), version_ids=(70,)))


# ---- document deletion ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", BACKENDS)
def test_deleting_a_document_drops_its_cached_answer_and_retrieval_and_the_next_question_is_computed(backend):
    w = World(backend)
    first = w.ask()
    assert first.status == "answered" and w.entries("answer") == 1 and w.entries("query") == 1
    w.freeze_state()  # only the lifecycle hook can know the document is gone
    del w.db.rows[1]
    result = lifecycle.document_deleted(1, managers=[w.manager], settings=w.config)
    assert result.removed == {"query": 1, "answer": 1} and result.errors == () and result.skipped is None
    assert w.entries("answer") == 0 and w.entries("query") == 0
    again = w.ask()
    assert w.lookups("hit") == 0 and w.lookups("revalidation_failed") == 0  # dropped before the read: no stale entry was even opened
    assert again.citations == [] and len(w.llm.calls) == 2  # computed again, from what is live now: the deleted document is not cited


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_answer_cache_and_the_retrieval_cache_are_each_invalidated(backend):
    only_answers = World(backend, ops={"query_cache_enabled": False})
    only_answers.ask()
    assert only_answers.entries("answer") == 1
    assert lifecycle.document_deleted(1, managers=[only_answers.manager], settings=only_answers.config).removed == {"answer": 1, "query": 0}
    only_queries = World(backend, ops={"answer_cache_enabled": False})
    only_queries.ask()
    assert only_queries.entries("query") == 1
    searches = only_queries.db.searches
    assert lifecycle.document_deleted(2, managers=[only_queries.manager], settings=only_queries.config).removed == {"query": 1, "answer": 0}
    only_queries.ask()
    assert only_queries.db.searches == searches + 1  # the retrieval really ran again


@pytest.mark.parametrize("backend", BACKENDS)
def test_unrelated_entries_stay_available(backend):
    w = World(backend)
    w.ask()  # the answer cites document 1; the retrieval touched documents 1 and 2
    unrelated_entry(w, 7, "answer")
    unrelated_entry(w, 7, "query")
    result = lifecycle.document_deleted(2, managers=[w.manager], settings=w.config)
    assert result.removed == {"query": 1, "answer": 0}  # the retrieval used document 2; the answer did not
    assert w.entries("answer") == 2 and w.entries("query") == 1  # the answer for document 1 and both unrelated entries are still there
    assert w.manager.stores["answer"].get("unrelated-key") is not None and w.manager.stores["query"].get("unrelated-key") is not None
    assert w.ask().status == "answered" and w.lookups("hit") == 1  # and the document-1 answer is still served from the cache


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_document_nothing_cached_depends_on_changes_nothing(backend):
    w = World(backend)
    w.ask()
    assert lifecycle.document_deleted(99, managers=[w.manager], settings=w.config).total == 0 and w.entries("answer") == 1


# ---- update, activation and reactivation ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", BACKENDS)
def test_activating_a_new_version_drops_what_was_cached_from_the_previous_one(backend):
    w = World(backend)
    old = w.ask()
    assert old.citations[0].version == 1
    w.freeze_state()
    w.db.set(1, version_id=11, version_number=2, content="Zephyrine Quillfeather filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025 (amended).")
    result = lifecycle.version_activated(1, 11, [10], managers=[w.manager], settings=w.config)
    assert result.removed["answer"] == 1 and w.entries("answer") == 0
    fresh = w.ask()
    assert fresh.citations[0].version == 2 and w.lookups("hit") == 0 and w.lookups("revalidation_failed") == 0  # the latest version, and no stale read
    assert len(w.llm.calls) == 2


@pytest.mark.parametrize("backend", BACKENDS)
def test_entries_are_found_by_the_archived_version_alone(backend):
    w = World(backend)
    w.ask()
    assert lifecycle.version_activated(99, None, [10], managers=[w.manager], settings=w.config).removed["answer"] == 1  # version 10 only, another document id
    assert w.entries("answer") == 0


@pytest.mark.parametrize("backend", BACKENDS)
def test_reactivating_an_older_or_archived_version_invalidates_what_was_cached_while_the_other_was_live(backend):
    w = World(backend)
    w.db.set(1, version_id=11, version_number=2)
    assert w.ask().citations[0].version == 2  # cached while version 2 is live
    w.freeze_state()
    w.db.set(1, version_id=10, version_number=1)  # the archived version 1 is made live again (the same activation path as an update)
    result = lifecycle.version_activated(1, 10, [11], managers=[w.manager], settings=w.config)
    assert result.removed["answer"] == 1
    assert w.ask().citations[0].version == 1 and w.lookups("hit") == 0


# ---- start fresh ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", BACKENDS)
def test_start_fresh_drops_every_entry_of_both_caches_even_ones_with_unknown_documents(backend):
    w = World(backend)
    w.ask()
    unrelated_entry(w, 7, "answer")
    result = lifecycle.everything_changed("start_fresh", managers=[w.manager], settings=w.config)
    assert result.removed == {"query": 1, "answer": 2} and w.entries("answer") == 0 and w.entries("query") == 0
    assert w.metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="start_fresh") == 2


# ---- permission changes -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", BACKENDS)
def test_a_policy_change_empties_the_caches_and_a_cached_answer_is_not_reused_by_a_user_who_lost_access(backend, monkeypatch):
    monkeypatch.delenv("SEARCH_ACCESS_RULES_JSON", raising=False)
    config = cache_config(ops={"cache_backend": backend})
    w = World(backend, keys=keys_for(config, policy=access_policy_fingerprint))
    first = w.ask(who=user(name="asha"))
    assert first.status == "answered" and w.entries("answer") == 1
    w.ask(who=user(name="asha"))
    assert w.lookups("hit") == 1
    # the rules change: asha may now see only another client's folder
    monkeypatch.setenv("SEARCH_ACCESS_RULES_JSON", '{"users": {"asha": {"folders": ["clients/other"]}}}')
    after = w.ask(who=user(name="asha", access=AccessScope(folders=("clients/other",))))
    assert after.answer is None and after.citations == [] and w.lookups("hit") == 1  # not served from the cache
    assert w.metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="permissions_changed") == 1
    assert w.manager.stores[NAME].get("anything") is None and w.entries("answer") == 0


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_user_who_lost_access_is_refused_by_revalidation_even_if_the_key_would_not_change(backend):
    from tests.test_cache_answer import blind_keys
    config = cache_config(ops={"cache_backend": backend})
    w = World(backend, keys=blind_keys(config))
    assert w.ask().status == "answered"
    outsider = w.ask(who=user(name="eve", access=AccessScope(folders=("clients/other",))))
    assert outsider.answer is None and outsider.citations == [] and w.lookups("hit") == 0
    assert w.metrics.registry.value("rag_cache_revalidation_failures_total", cache=NAME, reason="not_live_or_not_authorized") == 1


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_explicit_permission_change_empties_the_caches(backend):
    w = World(backend)
    w.ask()
    assert lifecycle.everything_changed("permissions_changed", managers=[w.manager], settings=w.config).total == 2 and w.entries("answer") == 0
    assert w.metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="permissions_changed") == 1


# ---- Redis shared by several workers ----------------------------------------------------------------------------------------------------

def test_invalidating_in_one_worker_reaches_the_others_through_the_shared_redis():
    first = World("redis")
    second = World("redis", db=first.db, client=first.client)
    third = World("redis", db=first.db, client=first.client)
    first.ask()
    assert second.ask().status == "answered" and second.lookups("hit") == 1 and len(second.llm.calls) == 0  # second worker read the first's entry
    result = lifecycle.document_deleted(1, managers=[first.manager, second.manager, third.manager], settings=first.config)
    assert result.shared and result.removed == {"query": 1, "answer": 1}  # the one shared store was invalidated once, not once per worker
    assert second.entries("answer") == 0 and third.entries("answer") == 0
    third.ask()
    assert third.lookups("hit") == 0 and len(third.llm.calls) == 1


def test_a_pipeline_worker_without_a_cache_manager_invalidates_the_shared_redis_directly():
    import time
    api = World("redis", client=FakeRedis(Clock(time.time())))  # real time: the worker's own store handle reads the real clock, as in production
    api.ask()
    other_api = World("redis", db=api.db, client=api.client)
    api.client.set("lock:ingest", "1")
    api.client.set("worker:w1", "{}")
    api.client.set("embedcache:abc", "vector")
    result = lifecycle.version_activated(1, 11, [10], managers=[], settings=api.config, client_factory=lambda: api.client)  # as in the acceptance stage
    assert result.shared and result.removed["answer"] == 1 and result.errors == ()
    assert api.entries("answer") == 0 and other_api.entries("answer") == 0
    for foreign in ("lock:ingest", "worker:w1", "embedcache:abc"):
        assert foreign in api.client.data
    assert "flushdb" not in api.client.log and "keys" not in api.client.log


def test_a_pipeline_worker_on_the_memory_backend_cannot_reach_the_apis_memory_and_does_not_try():
    api = World("memory")
    api.ask()
    result = lifecycle.document_deleted(1, managers=[], settings=api.config)
    assert result.total == 0 and not result.shared and result.errors == () and api.entries("answer") == 1
    # the API drops it itself on its next request, when it sees the live-version fingerprint change
    api.db.set(1, live=False)
    api.ask()
    assert api.metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="live_state_changed") == 1


def test_the_shared_store_is_not_used_by_a_worker_when_the_stable_secret_is_missing(monkeypatch):
    monkeypatch.delenv(SECRET_ENV)
    config = cache_config(ops={"cache_backend": "redis"})
    asked = []
    assert lifecycle.document_deleted(1, managers=[], settings=config, client_factory=lambda: asked.append(1)).total == 0 and asked == []


# ---- the manager registry ---------------------------------------------------------------------------------------------------------------

def test_every_manager_of_the_process_is_reached_by_default_and_a_discarded_one_is_forgotten():
    a, b = World("memory"), World("memory", db=FakeDb())
    a.ask()
    b.ask()
    assert {a.manager, b.manager} <= set(LIVE_MANAGERS)
    result = lifecycle.document_deleted(1, settings=a.config)  # no managers given: the registry
    assert result.removed == {"query": 2, "answer": 2}
    del b
    gc.collect()
    assert a.manager in LIVE_MANAGERS and len(LIVE_MANAGERS) == 1


# ---- when it must do nothing, or fail safely --------------------------------------------------------------------------------------------

def test_nothing_is_attempted_while_both_caches_are_switched_off():
    client = FakeRedis(Clock())
    config = cache_config(ops={"cache_enabled": False, "cache_backend": "redis"})
    result = lifecycle.document_deleted(1, managers=[], settings=config, client_factory=lambda: client)
    assert result.skipped == "caches_off" and result.total == 0 and client.log == []


def test_unreadable_settings_skip_the_invalidation_and_never_raise(monkeypatch):
    def broken():
        raise ValueError("RAG_CACHE_TTL_SECONDS: cannot read 'x'")
    monkeypatch.setattr(lifecycle.RagSettings, "from_env", staticmethod(broken))
    result = lifecycle.document_deleted(1, managers=[])
    assert result.skipped == "settings_unreadable" and result.errors == ("ValueError",)


def test_redis_down_is_reported_as_a_code_and_never_raised_and_the_other_managers_still_run(caplog):
    broken = World("redis")
    broken.ask()
    for store in broken.manager.stores.values():
        store.client = BrokenRedis()
    healthy = World("memory", db=broken.db)
    healthy.ask()
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        result = lifecycle.document_deleted(1, managers=[broken.manager, healthy.manager], settings=healthy.config)
    assert result.errors == ("ConnectionError",) and result.removed == {"query": 1, "answer": 1}  # the memory manager's entries were still dropped
    assert "topsecret" not in caplog.text and "redis://" not in caplog.text


def test_a_worker_that_cannot_reach_redis_reports_the_error_and_the_stale_entry_is_still_refused_on_read():
    w = World("redis")
    w.ask()
    w.freeze_state()
    del w.db.rows[1]
    result = lifecycle.document_deleted(1, managers=[], settings=w.config, client_factory=lambda: BrokenRedis())
    assert result.errors == ("ConnectionError",) and w.entries("answer") == 1  # the entry could not be dropped...
    again = w.ask()
    assert again.citations == [] or all(c.document_id != 1 for c in again.citations)  # ...but revalidation refuses it: nothing stale is returned
    assert w.lookups("hit") == 0 and w.metrics.registry.value("rag_cache_revalidation_failures_total", cache=NAME, reason="not_live_or_not_authorized") == 1


def test_a_broken_manager_never_raises_out_of_the_lifecycle(monkeypatch):
    w = World("memory")
    monkeypatch.setattr(w.manager, "invalidate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert lifecycle.document_deleted(1, managers=[w.manager], settings=w.config).errors == ("RuntimeError",)


# ---- where the lifecycle operations call it ---------------------------------------------------------------------------------------------

@contextmanager
def fake_transaction(events, row=None):
    class Conn:
        def execute(self, *a, **k):
            return SimpleNamespace(fetchone=lambda: row, fetchall=lambda: [])
    yield Conn()
    events.append("commit")


def test_deleting_a_document_invalidates_after_the_commit(monkeypatch):
    from app.services import job_actions
    events = []
    monkeypatch.setattr(job_actions, "db", lambda: fake_transaction(events, {"file_name": "a.pdf"}))
    monkeypatch.setattr(job_actions, "audit", lambda *a, **k: events.append("audit"))
    monkeypatch.setattr(job_actions.cache_hooks, "document_deleted", lambda document_id: events.append(("invalidate", document_id)))
    job_actions.delete_document(5, "admin")
    assert events == ["audit", "commit", ("invalidate", 5)]


def test_a_document_that_does_not_exist_invalidates_nothing(monkeypatch):
    from app.services import job_actions
    events = []
    monkeypatch.setattr(job_actions, "db", lambda: fake_transaction(events, None))
    monkeypatch.setattr(job_actions.cache_hooks, "document_deleted", lambda document_id: events.append("invalidate"))
    with pytest.raises(job_actions.ActionError):
        job_actions.delete_document(5, "admin")
    assert "invalidate" not in events


def test_a_cache_failure_never_fails_a_document_deletion(monkeypatch):
    from app.services import job_actions
    monkeypatch.setattr(job_actions, "db", lambda: fake_transaction([], {"file_name": "a.pdf"}))
    monkeypatch.setattr(job_actions, "audit", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle, "document_deleted", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("redis down")))
    job_actions.delete_document(5, "admin")  # returns normally


def acceptance_world(monkeypatch, activate):
    from app.pipeline import acceptance_stage as stage
    events = []
    monkeypatch.setattr(stage, "chunk_tag", lambda ctx: "tag")
    monkeypatch.setattr(stage, "db", lambda: fake_transaction(events))
    monkeypatch.setattr(stage, "run_checks", lambda conn, ctx, tag: [("check", True, {}, True)])
    monkeypatch.setattr(stage, "activate", activate)
    monkeypatch.setattr(stage, "save_test_results", lambda *a, **k: events.append("saved"))
    monkeypatch.setattr(stage.cache_hooks, "version_activated", lambda document_id, version_id=None, archived=(): events.append(("invalidate", document_id, version_id)))

    def fail(ctx, tag, results, names):
        raise stage.PermanentError("acceptance failed", "failed")
    monkeypatch.setattr(stage, "fail_acceptance", fail)
    ctx = SimpleNamespace(document_id=3, version_id=30, job_id=1, info=lambda *a: None, warn=lambda *a: None)
    return stage, ctx, events


def test_activating_a_version_invalidates_after_the_swap_is_committed(monkeypatch):
    stage, ctx, events = acceptance_world(monkeypatch, lambda ctx, tag: events_after(events, "activated") or [])
    stage.acceptance(ctx)
    assert events.index("activated") < events.index(("invalidate", 3, 30)) < events.index("saved")


def events_after(events, name):
    events.append(name)


def test_a_failed_activation_is_rolled_back_and_invalidates_nothing(monkeypatch):
    holder = {}

    def activate(ctx, tag):
        raise holder["stage"].ActivationFailed([("rollback_works", False, {}, True)])
    stage, ctx, events = acceptance_world(monkeypatch, activate)
    holder["stage"] = stage
    with pytest.raises(stage.PermanentError):
        stage.acceptance(ctx)
    assert not any(isinstance(e, tuple) and e[0] == "invalidate" for e in events)


def test_start_fresh_invalidates_every_entry_after_the_tables_are_emptied(monkeypatch):
    from app.services import fresh_start
    events = []
    monkeypatch.setattr(fresh_start, "preview", lambda: {"blocked_reason": None, "documents": 1, "pages": 1, "chunks": 1, "vectors": 1, "jobs": 1,
                                                         "archive_folder": "x"})
    monkeypatch.setattr(fresh_start, "db", lambda: fake_transaction(events))
    monkeypatch.setattr(fresh_start, "audit", lambda *a, **k: None)
    monkeypatch.setattr(fresh_start, "archive_files", lambda stamp: {})
    monkeypatch.setattr(fresh_start, "clear_redis_markers", lambda: None)
    monkeypatch.setattr(fresh_start, "purge_all", lambda: 0)
    monkeypatch.setattr(fresh_start.cache_hooks, "everything_changed", lambda reason="explicit": events.append(("invalidate", reason)))
    fresh_start.start_fresh("START FRESH", "admin")
    assert events == ["commit", ("invalidate", "start_fresh")]
