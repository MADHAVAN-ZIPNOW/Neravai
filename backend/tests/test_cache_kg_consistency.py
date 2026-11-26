"""Knowledge graph cache consistency: with the graph ON the cache keys carry the graph revision (a counter in Neo4j that moves only when graph data really
changes), so a cached answer or retrieval built before a graph change cannot be reused after it, in any worker, on the memory and the Redis backend; the
ingestion that changed the graph also drops the entries that depend on the changed documents; failures never break the graph write or the answer; and with
the graph OFF or the caches OFF nothing changes."""
import time
from types import SimpleNamespace

import pytest

from app.kg.graphstore.driver import GraphUnavailable
from app.kg.ingest import Ingestor
from app.kg.report import IngestReport
from app.rag.cache import kg_state, lifecycle
from app.rag.cache.keys import SECRET_ENV, KeyBuilder
from app.rag.cache.kg_state import GraphRevisionUnavailable, graph_revision, kg_cache_part
from app.rag.cache.manager import LIVE_MANAGERS
from app.rag.models import RagRequest
from tests.a6_helpers import SECRET_QUESTION, cache_config, user
from tests.fake_neo4j import FakeDriver
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis
from tests.test_cache_lifecycle import World, unrelated_entry
from tests.test_kg_revision import E, N, payloads_and_resolver, scripted

GOOD_SECRET = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
NOW = "2026-11-25T10:00:00+00:00"


class Graph:
    """The Neo4j revision counter, as every API worker reads it."""

    def __init__(self):
        self.revision, self.reads, self.down = 1, 0, False

    def read(self, kg_env):
        self.reads += 1
        if self.down:
            raise GraphUnavailable("GRAPH_UNAVAILABLE")
        return self.revision


@pytest.fixture
def graph(monkeypatch):
    LIVE_MANAGERS.clear()
    kg_state.forget()
    monkeypatch.setenv("KG_ENABLED", "1")
    monkeypatch.setenv("KG_REVISION_CACHE_SECONDS", "0")  # every lookup reads the graph: no remembered view hides a change
    monkeypatch.setenv(SECRET_ENV, GOOD_SECRET)
    state = Graph()
    monkeypatch.setattr(kg_state, "read_from_graph", state.read)
    yield state
    LIVE_MANAGERS.clear()
    kg_state.forget()


def realtime_redis():
    return FakeRedis(Clock(time.time()))  # the worker-side store handles read the real clock, as in production


# ---- the key ----------------------------------------------------------------------------------------------------------------------------

def test_with_the_graph_off_the_key_part_is_empty_and_the_graph_is_never_read(graph, monkeypatch):
    monkeypatch.delenv("KG_ENABLED")
    assert kg_cache_part() is None and graph.reads == 0
    w = World("memory")
    w.ask()
    w.ask()
    assert w.lookups("hit") == 1 and graph.reads == 0 and w.db.searches == 1


def test_with_the_graph_on_the_key_part_holds_the_settings_and_the_revision(graph):
    part = kg_cache_part()
    assert part["kg"]["revision"] == 1 and part["kg"]["kg_env"] == "dev" and "search_mode" in part["kg"] and graph.reads == 1


def test_the_revision_changes_the_key_and_nothing_else_does_so_the_secret_and_hmac_are_unchanged(graph):
    config = cache_config()
    parts = dict(prompts={}, embedding_tag=lambda: "t", policy=lambda: "p")
    request = RagRequest(question=SECRET_QUESTION)

    def key(builder, revision):
        graph.revision = revision
        return builder.key_for("answer", request, user(), "english", "live-1", kg_cache_part())

    first, second = KeyBuilder(config, **parts), KeyBuilder(config, **parts)  # two workers with the same stable secret (from the environment)
    assert first.secret_source == second.secret_source == "environment"
    a, b = key(first, 1), key(second, 1)
    assert a.key == b.key and a.seal_key == b.seal_key and len(a.key) == 64 and int(a.key, 16) >= 0  # HMAC-SHA256 hex, the same in every worker
    assert key(first, 2).key != a.key and key(second, 2).key == key(first, 2).key


def test_the_graph_part_is_not_added_to_a_key_when_the_plan_does_not_search_the_graph(graph):
    from app.rag.cache.query_cache import key_extra
    from app.rag.models import RetrievalPlan
    plan = RetrievalPlan.model_construct(queries=(), methods=("dense", "bm25"), top_k=5, hard_filters=None, metadata_filters=None)
    assert set(key_extra(plan)) == {"plan"} and graph.reads == 0
    with_graph = RetrievalPlan.model_construct(queries=(), methods=("dense", "kg"), top_k=5, hard_filters=None, metadata_filters=None)
    assert set(key_extra(with_graph)) == {"plan", "kg"} and graph.reads == 1


# ---- consistency of the answer cache and the retrieval cache ----------------------------------------------------------------------------

@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_a_cached_answer_is_not_reused_after_the_graph_changed(graph, backend):
    w = World(backend)
    first = w.ask()
    assert first.status == "answered" and len(w.llm.calls) == 1
    assert w.ask().status == "answered" and w.lookups("hit") == 1 and len(w.llm.calls) == 1  # same revision: served from the cache
    graph.revision += 1  # another process changed the graph; nobody told this worker
    again = w.ask()
    assert again.status == "answered" and w.lookups("hit") == 1 and w.lookups("miss") == 2 and len(w.llm.calls) == 2  # computed again
    w.ask()
    assert w.lookups("hit") == 2 and len(w.llm.calls) == 2  # and cached under the new revision


@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_a_cached_retrieval_is_not_reused_after_the_graph_changed(graph, backend):
    w = World(backend, ops={"answer_cache_enabled": False})
    w.ask()
    w.ask()
    assert w.db.searches == 1 and w.lookups("hit", "query") == 1  # the second question reused the cached retrieval
    graph.revision += 1
    w.ask()
    assert w.db.searches == 2 and w.lookups("hit", "query") == 1  # the graph moved: the search ran again
    w.ask()
    assert w.db.searches == 2 and w.lookups("hit", "query") == 2


def test_an_unchanged_graph_keeps_serving_the_cache_however_often_the_revision_is_read(graph):
    w = World("memory")
    for _ in range(5):
        w.ask()
    assert w.lookups("hit") == 4 and len(w.llm.calls) == 1 and graph.reads >= 5


def test_two_api_workers_on_one_redis_agree_on_what_is_current(graph):
    a = World("redis")
    b = World("redis", db=a.db, client=a.client)
    a.ask()
    assert b.ask().status == "answered" and b.lookups("hit") == 1 and len(b.llm.calls) == 0  # b reads a's entry: same secret, same revision
    graph.revision += 1  # a background worker changed the graph
    assert a.ask().status == "answered"  # a does not serve the old entry: it computes, and caches under the new revision
    assert a.lookups("hit") == 0 and len(a.llm.calls) == 2
    assert b.ask().status == "answered"  # b does not serve the old entry either: the one it reads now is the one a just wrote under the new revision
    assert b.lookups("hit") == 2 and len(b.llm.calls) == 0 and len(a.llm.calls) + len(b.llm.calls) == 2  # two model calls in total, none for the stale entry


# ---- targeted invalidation after a graph change -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", ["memory", "redis"])
def test_a_graph_change_drops_only_the_entries_that_depend_on_the_changed_documents(graph, backend):
    w = World(backend)
    w.ask()  # the answer cites document 1; the retrieval touched documents 1 and 2
    unrelated_entry(w, 7, "answer")
    unrelated_entry(w, 7, "query")
    result = lifecycle.graph_changed([2], managers=[w.manager], settings=w.config)
    assert result.removed == {"query": 1, "answer": 0} and result.errors == () and not result.skipped
    assert w.entries("answer") == 2 and w.entries("query") == 1  # the document-1 answer and both unrelated entries stay
    assert w.ask().status == "answered" and w.lookups("hit") == 1
    changed = lifecycle.graph_changed([1], managers=[w.manager], settings=w.config)
    assert changed.removed["answer"] == 1 and w.manager.stores["answer"].get("unrelated-key") is not None
    assert w.metrics.registry.value("rag_cache_invalidations_total", cache="answer", trigger="graph_changed") == 1


def test_a_graph_change_makes_this_process_read_the_new_revision_at_once(graph, monkeypatch):
    monkeypatch.setenv("KG_REVISION_CACHE_SECONDS", "30")
    assert graph_revision("dev") == 1 and graph_revision("dev") == 1 and graph.reads == 1  # remembered
    graph.revision = 2
    assert graph_revision("dev") == 1  # another worker's change is seen after the short window...
    lifecycle.graph_changed([1], managers=[], settings=cache_config(ops={"cache_enabled": False}))
    assert graph_revision("dev") == 2  # ...but the process that made the change reads it straight away


def test_no_documents_means_nothing_to_drop(graph):
    client = realtime_redis()
    config = cache_config(ops={"cache_backend": "redis"})
    result = lifecycle.graph_changed([], managers=[], settings=config, client_factory=lambda: client)
    assert result.skipped == "no_documents" and client.log == []


# ---- the ingestion run: background worker and API process -------------------------------------------------------------------------------

def run_ingestion(before, after, monkeypatch, documents=(1, 1), **verify):
    payloads, resolver = payloads_and_resolver((1, 2), documents)
    driver = FakeDriver(scripted(payloads, before, after, **verify))
    report = IngestReport("write", "dev", "scripted/test", 2)
    Ingestor(None, SimpleNamespace(version="scripted/test"), driver=driver)._write(report, payloads, resolver, "dev", NOW)
    return report


def switch_caches_on(monkeypatch, client):
    for name in ("RAG_CACHE_ENABLED", "RAG_ANSWER_CACHE_ENABLED", "RAG_QUERY_CACHE_ENABLED"):
        monkeypatch.setenv(name, "true")
    monkeypatch.setenv("RAG_CACHE_BACKEND", "redis")
    monkeypatch.setattr(lifecycle, "redis_client", lambda: client)


def test_a_background_worker_that_changes_the_graph_drops_the_shared_entries_through_the_real_hook_chain(graph, monkeypatch):
    client = realtime_redis()
    switch_caches_on(monkeypatch, client)
    api = World("redis", client=client)
    api.ask()
    unrelated_entry(api, 7, "answer")
    assert api.entries("answer") == 2
    LIVE_MANAGERS.clear()  # the ingestion worker is another process: it has no cache manager, only the shared Redis
    report = run_ingestion(([], []), (N, E), monkeypatch)
    assert report.errors == [] and report.written["graph_changed"] == 1
    assert api.entries("answer") == 1 and api.entries("query") == 0  # the entries for document 1 are gone from the shared store; document 7's stays
    assert api.manager.stores["answer"].get("unrelated-key") is not None


def test_the_auto_ingest_loop_inside_the_api_process_reaches_its_own_manager(graph, monkeypatch):
    client = realtime_redis()
    switch_caches_on(monkeypatch, client)
    api = World("redis", client=client)  # registered in LIVE_MANAGERS: the same process
    api.ask()
    other = World("redis", db=api.db, client=client)
    run_ingestion(([], []), (N, E), monkeypatch)
    assert api.entries("answer") == 0 and other.entries("answer") == 0  # one shared store, every API worker sees it gone


def test_an_ingestion_that_changed_nothing_leaves_every_cached_entry(graph, monkeypatch):
    client = realtime_redis()
    switch_caches_on(monkeypatch, client)
    api = World("redis", client=client)
    api.ask()
    report = run_ingestion((N, E), (N, E), monkeypatch)
    assert "graph_changed" not in report.written and api.entries("answer") == 1 and api.entries("query") == 1
    assert api.ask().status == "answered" and api.lookups("hit") == 1


def test_a_failed_graph_write_drops_nothing(graph, monkeypatch):
    client = realtime_redis()
    switch_caches_on(monkeypatch, client)
    api = World("redis", client=client)
    api.ask()
    report = run_ingestion(([], []), (N, E), monkeypatch, chunks=1)  # verification fails: the batch and its revision bump are rolled back
    assert report.errors == ["VERIFY_COUNTS_MISMATCH"] and "graph_changed" not in report.written
    assert api.entries("answer") == 1 and api.entries("query") == 1


# ---- failures ---------------------------------------------------------------------------------------------------------------------------

def test_redis_down_while_the_graph_changes_is_reported_as_a_code_and_the_graph_write_still_succeeds(graph, monkeypatch, caplog):
    client = realtime_redis()
    switch_caches_on(monkeypatch, client)
    api = World("redis", client=client)
    api.ask()
    for store in api.manager.stores.values():
        store.client = BrokenRedis()
    result = lifecycle.graph_changed([1], managers=[api.manager], settings=api.config)
    assert result.errors == ("ConnectionError",) and not result.removed
    monkeypatch.setattr(lifecycle, "redis_client", lambda: BrokenRedis())
    LIVE_MANAGERS.clear()
    report = run_ingestion(([], []), (N, E), monkeypatch)  # the real hook chain, from a worker, with Redis down
    assert report.errors == [] and report.batches[0]["status"] == "committed" and report.written["graph_changed"] == 1
    assert "topsecret" not in caplog.text and "redis://" not in caplog.text


def test_a_graph_change_with_redis_down_still_cannot_serve_a_stale_answer(graph):
    w = World("redis")
    w.ask()
    for store in w.manager.stores.values():
        store.client = BrokenRedis()  # the explicit drop cannot happen...
    graph.revision += 1
    again = w.ask()  # ...but the revision in the key already makes the old entry unreachable (and Redis errors only mean a miss)
    assert again.status == "answered" and w.lookups("hit") == 0 and len(w.llm.calls) == 2


def test_an_unreadable_revision_bypasses_the_cache_without_breaking_the_answer(graph, monkeypatch):
    w = World("memory")
    w.ask()
    graph.down = True
    answer = w.ask()
    assert answer.status == "answered" and len(w.llm.calls) == 2  # computed, not served from an entry nobody could confirm
    assert w.lookups("error") == 1 and w.lookups("error", "query") == 1 and w.lookups("hit") == 0
    assert w.entries("answer") == 1 and w.entries("query") == 1  # and nothing was written under an unconfirmed revision
    graph.down = False
    assert w.ask().status == "answered" and w.lookups("hit") == 1  # the entry from before the outage is valid again: the graph did not change


def test_a_down_graph_is_not_asked_again_on_every_question(graph, monkeypatch):
    monkeypatch.setenv("KG_REVISION_CACHE_SECONDS", "30")
    graph.down = True
    for _ in range(3):
        with pytest.raises(GraphRevisionUnavailable) as unavailable:
            graph_revision("dev")
    assert graph.reads == 1 and unavailable.value.code == "GRAPH_UNAVAILABLE"
    kg_state.forget()
    with pytest.raises(GraphRevisionUnavailable):
        graph_revision("dev")
    assert graph.reads == 2


# ---- when the switches are off ----------------------------------------------------------------------------------------------------------

def test_with_the_cache_switches_off_the_graph_revision_is_never_read_and_nothing_is_attempted(graph):
    w = World("memory", ops={"cache_enabled": False})
    assert w.ask().status == "answered" and w.ask().status == "answered"
    assert graph.reads == 0 and len(w.llm.calls) == 2 and w.entries("answer") == 0
    client = realtime_redis()
    result = lifecycle.graph_changed([1], managers=[], settings=w.config, client_factory=lambda: client)
    assert result.skipped == "caches_off" and client.log == []


# ---- the remembered revision ------------------------------------------------------------------------------------------------------------

def test_the_revision_is_remembered_for_the_configured_time_only(monkeypatch):
    kg_state.forget()
    reads, now = [], [100.0]

    def reader(env):
        reads.append(env)
        return len(reads)
    monkeypatch.delenv("KG_REVISION_CACHE_SECONDS", raising=False)  # the default: one second
    clock = lambda: now[0]
    assert graph_revision("dev", reader, clock) == 1 and graph_revision("dev", reader, clock) == 1 and len(reads) == 1
    now[0] += 1.01
    assert graph_revision("dev", reader, clock) == 2
    assert graph_revision("other", reader, clock) == 3  # one memory per environment
    kg_state.forget("dev")
    assert graph_revision("dev", reader, clock) == 4 and graph_revision("other", reader, clock) == 3
    kg_state.forget()


@pytest.mark.parametrize("raw, expected", [(None, 1.0), ("", 1.0), ("0", 0.0), ("2.5", 2.5), ("-3", 0.0), ("9999", 60.0), ("soon", 1.0)])
def test_the_remembering_time_is_read_safely(raw, expected):
    assert kg_state.ttl_seconds({} if raw is None else {"KG_REVISION_CACHE_SECONDS": raw}) == expected
