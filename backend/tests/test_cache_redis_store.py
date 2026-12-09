"""RedisCacheStore: the same contract as MemoryCacheStore on a (fake) Redis: write, read, miss, native TTL expiry, delete, clear, bounded size,
invalidation, statistics, safe metadata only, a dedicated prefix that nothing else is touched through, and errors that propagate or are absorbed
exactly where the memory store's callers expect.

Also here, because it is the same store under test: the existing answer cache and query cache running on the Redis store, through the real service:
cache write after a verified answer, cache read with revalidation, sharing between API processes, expiry, authorisation, invalidation and a Redis
outage that must not break answering."""
import json

import pytest

from app.rag.cache.answer_cache import NAME
from app.rag.cache.keys import KeyBuilder
from app.rag.cache.manager import CacheManager
from app.rag.cache.redis_store import PREFIX, RedisCacheStore, meta_from_json, meta_to_json
from app.rag.cache.store import EntryMeta
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest
from app.search.access import AccessScope
from tests.a6_helpers import GOOD, SECRET_QUESTION, SECRET_SOURCE_1, SECRETS, FakeDb, ask, build, cache_config, keys_for, user
from tests.rag_answer_helpers import FakeLlm
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis

META = EntryMeta(status="answered", contract="rag-answers.v1", document_ids=(1, 2), version_ids=(10, 20), chunk_count=2, chunks=((1, 10), (2, 20)))


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def redis(clock):
    return FakeRedis(clock)


def store(redis, clock, name="answer", max_entries=10, ttl=300):
    return RedisCacheStore(redis, name, max_entries, ttl, clock=clock)


# ---- initialisation ---------------------------------------------------------------------------------------------------------------------

def test_the_store_starts_empty_and_touches_nothing_in_redis(redis, clock):
    s = store(redis, clock)
    assert len(s) == 0 and redis.data == {} and s.stats() == {"entries": 0, "max_entries": 10, "ttl_seconds": 300, "backend": "redis",
                                                              "evictions": 0, "expirations": 0}


@pytest.mark.parametrize("args", [(0, 300), (10, 0), (10, -1)])
def test_a_cache_needs_a_size_and_a_positive_ttl(redis, args):
    with pytest.raises(ValueError):
        RedisCacheStore(redis, "answer", *args)


@pytest.mark.parametrize("name, prefix", [("", PREFIX), ("a:b", PREFIX), ("a*", PREFIX), ("answer", ""), ("answer", "ra*g")])
def test_names_that_could_widen_a_pattern_are_refused(redis, name, prefix):
    with pytest.raises(ValueError):
        RedisCacheStore(redis, name, 10, 300, prefix=prefix)


def test_metadata_survives_the_round_trip_exactly():
    assert meta_from_json(meta_to_json(META)) == META
    assert meta_from_json(meta_to_json(EntryMeta())) == EntryMeta()


# ---- cache write and read ---------------------------------------------------------------------------------------------------------------

def test_a_written_entry_is_read_back_with_its_sealed_value_and_metadata(redis, clock):
    s = store(redis, clock)
    s.put("abc123", b"sealed-bytes", META)
    entry = s.get("abc123")
    assert entry is not None and entry.sealed == b"sealed-bytes" and entry.meta == META
    assert entry.created_at == clock.now and entry.expires_at == clock.now + 300 and len(s) == 1


def test_an_entry_lives_under_the_ragcache_prefix_with_a_native_expiry(redis, clock):
    store(redis, clock).put("abc123", b"v", META)
    assert set(redis.data) == {"ragcache:answer:e:abc123", "ragcache:answer:lru", "ragcache:answer:exp"}
    assert redis.ttl("ragcache:answer:e:abc123") == 300  # Redis itself expires it: no cleanup job is needed


def test_writing_the_same_key_again_replaces_it_and_restarts_its_ttl(redis, clock):
    s = store(redis, clock)
    s.put("k", b"one", META)
    clock.now += 200
    s.put("k", b"two", EntryMeta(status="answered"))
    assert s.get("k").sealed == b"two" and len(s) == 1 and redis.ttl("ragcache:answer:e:k") == 300


def test_two_stores_on_one_redis_share_entries_like_two_api_processes(redis, clock):
    store(redis, clock).put("k", b"v", META)
    other_process = store(redis, clock)
    assert other_process.get("k").sealed == b"v" and len(other_process) == 1


def test_the_two_caches_do_not_see_each_others_entries(redis, clock):
    store(redis, clock, "answer").put("k", b"v", META)
    assert store(redis, clock, "query").get("k") is None


# ---- cache miss and TTL -----------------------------------------------------------------------------------------------------------------

def test_an_unknown_key_is_a_miss(redis, clock):
    s = store(redis, clock)
    assert s.get("nothing") is None and s.stats()["expirations"] == 0 and len(s) == 0


def test_an_entry_expires_after_its_ttl_and_the_indexes_are_cleaned(redis, clock):
    s = store(redis, clock)
    s.put("k", b"v", META)
    clock.now += 299
    assert s.get("k") is not None
    clock.now += 1
    assert s.get("k") is None and len(s) == 0 and s.stats()["expirations"] == 1
    assert redis.data == {"ragcache:answer:stat:expirations": b"1"}  # nothing else is left behind


def test_an_entry_past_its_ttl_is_a_miss_even_if_redis_has_not_removed_it_yet(redis, clock):
    s = store(redis, clock)
    s.put("k", b"v", META)
    redis.expires["ragcache:answer:e:k"] += 1000  # Redis is late: our own check still refuses it
    clock.now += 301
    assert s.get("k") is None and "ragcache:answer:e:k" not in redis.data


def test_expired_entries_can_be_purged_in_bulk(redis, clock):
    s = store(redis, clock, ttl=5)
    s.put("a", b"v", META)
    clock.now += 10
    s.put("b", b"v", META)
    assert len(s) == 1 and s.stats()["expirations"] == 1 and s.purge_expired() == 0


def test_the_ttl_given_to_the_store_is_the_ttl_redis_applies(redis, clock):
    store(redis, clock, ttl=42).put("k", b"v", META)
    assert redis.ttl("ragcache:answer:e:k") == 42


# ---- delete and clear -------------------------------------------------------------------------------------------------------------------

def test_delete_removes_one_entry_and_says_whether_it_existed(redis, clock):
    s = store(redis, clock)
    s.put("a", b"v", META)
    s.put("b", b"v", META)
    assert s.delete("a") is True and s.get("a") is None and s.get("b") is not None and len(s) == 1
    assert s.delete("a") is False and s.delete("missing") is False


def test_clear_removes_only_this_caches_entries_and_never_other_redis_data(redis, clock):
    redis.set("lock:ingest", "1")
    redis.set("worker:w1", "{}")
    redis.set("embedcache:abc", "vector")
    redis.set("ragcache:other:e:x", "belongs to another cache")
    answers, queries = store(redis, clock, "answer"), store(redis, clock, "query")
    for name in "abc":
        answers.put(name, b"v", META)
    queries.put("q", b"v", META)
    assert answers.clear() == 3 and len(answers) == 0 and answers.get("a") is None
    assert queries.get("q") is not None
    for foreign in ("lock:ingest", "worker:w1", "embedcache:abc", "ragcache:other:e:x"):
        assert foreign in redis.data, foreign


def test_clear_also_finds_entries_the_index_lost(redis, clock):
    s = store(redis, clock)
    s.put("a", b"v", META)
    del redis.data["ragcache:answer:exp"], redis.data["ragcache:answer:lru"]  # the indexes were lost; the entry itself is still there
    assert s.clear() == 1 and "ragcache:answer:e:a" not in redis.data


def test_flushdb_and_keys_are_never_called(redis, clock):
    s = store(redis, clock)
    s.put("a", b"v", META)
    s.get("a"), s.delete("a"), s.clear(), len(s), s.stats(), s.invalidate_where(lambda m: True)  # the fake raises if any of them used FLUSHDB or KEYS
    assert "flushdb" not in redis.log and "keys" not in redis.log


# ---- bound, invalidation, statistics ---------------------------------------------------------------------------------------------------

def test_the_store_never_holds_more_than_max_entries_and_drops_the_least_recently_used(redis, clock):
    s = store(redis, clock, max_entries=3)
    for name in "abc":
        clock.now += 1
        s.put(name, b"v", META)
    clock.now += 1
    s.get("a")  # a is now the most recently used
    clock.now += 1
    s.put("d", b"v", META)
    assert len(s) == 3 and s.get("b") is None and s.get("a") is not None and s.stats()["evictions"] == 1
    for index in range(50):
        clock.now += 1
        s.put(f"x{index}", b"v", META)
    assert len(s) == 3 and not any(key.startswith("ragcache:answer:e:b") for key in redis.data)


def test_explicit_invalidation_by_document_by_version_and_by_everything(redis, clock):
    s = store(redis, clock)
    s.put("a", b"v", EntryMeta(document_ids=(1,), version_ids=(10,)))
    s.put("b", b"v", EntryMeta(document_ids=(2,), version_ids=(20,)))
    s.put("c", b"v", EntryMeta(document_ids=(3,), version_ids=(30,)))
    assert s.invalidate_where(lambda m: 1 in m.document_ids) == 1 and s.get("a") is None
    assert s.invalidate_where(lambda m: 20 in m.version_ids) == 1 and s.get("b") is None
    assert s.clear() == 1 and len(s) == 0


def test_unreadable_metadata_is_dropped_by_invalidation_and_is_a_miss_on_read(redis, clock):
    s = store(redis, clock)
    s.put("a", b"v", META)
    s.put("b", b"v", META)
    redis.data["ragcache:answer:e:a"][b"meta"] = b"not json"
    redis.data["ragcache:answer:e:b"][b"meta"] = b"not json"
    assert s.get("a") is None and "ragcache:answer:e:a" not in redis.data  # an uncertain value is a miss, and is removed
    assert s.invalidate_where(lambda m: False) == 1 and "ragcache:answer:e:b" not in redis.data


def test_statistics_report_size_limits_backend_and_counters(redis, clock):
    s = store(redis, clock, max_entries=2, ttl=60)
    for name in "abc":
        clock.now += 1
        s.put(name, b"v", META)
    clock.now += 100
    assert s.stats() == {"entries": 0, "max_entries": 2, "ttl_seconds": 60, "backend": "redis", "evictions": 1, "expirations": 2}


# ---- what is stored ---------------------------------------------------------------------------------------------------------------------

def test_redis_holds_only_the_sealed_value_and_safe_metadata(redis, clock):
    s = store(redis, clock)
    s.put("hmackey", b"\x8f\x02sealed\xaa", META)
    dump = redis.raw_dump()
    assert b"answered" in dump and b"rag-answers.v1" in dump  # codes and ids
    entry, = s.raw_values()
    assert entry[0] == "hmackey" and entry[1].sealed == b"\x8f\x02sealed\xaa"


# ---- errors -----------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("call", [lambda s: s.get("k"), lambda s: s.put("k", b"v", META), lambda s: s.delete("k"), lambda s: s.clear()])
def test_a_redis_error_propagates_from_the_operations_so_callers_treat_it_as_a_miss(call):
    with pytest.raises(ConnectionError):
        call(RedisCacheStore(BrokenRedis(), "answer", 10, 300))


def test_the_size_gauge_and_statistics_never_raise_and_never_expose_the_error_text(clock, redis, caplog):
    s = store(redis, clock)
    s.put("k", b"v", META)
    assert len(s) == 1
    s.client = BrokenRedis()
    with caplog.at_level("ERROR", logger="rag.cache"):
        assert len(s) == 1  # the last known size
        stats = s.stats()
    assert stats["error"] == "ConnectionError" and stats["backend"] == "redis" and stats["entries"] == 1
    assert "topsecret" not in caplog.text and "redis_size_unavailable" in caplog.text


# ---- the answer cache and the query cache on the Redis store ---------------------------------------------------------------------------------

ANSWER_ONLY = {"query_cache_enabled": False}
BOTH = {}


def redis_stores(client, config):
    ops = config.ops
    return {name: RedisCacheStore(client, name, ops.cache_max_entries, ops.cache_ttl_seconds, clock=client.clock) for name in ("query", "answer")}


def service(client, db=None, llm=None, config=None, metrics=None, keys=None):
    """One API process: its own service, manager and key builder, on a Redis it shares with the others."""
    db = db or FakeDb()
    config = config or cache_config(ops={**ANSWER_ONLY, "cache_backend": "redis"})
    metrics = metrics or RagMetrics()
    manager = CacheManager(config, metrics, keys=keys or keys_for(config), live_state=db, checker=db, stores=redis_stores(client, config))
    llm = llm or FakeLlm(GOOD)
    return build(db, llm=llm, config=config, metrics=metrics, manager=manager), db, manager, metrics, llm


def lookups(metrics, outcome, cache=NAME):
    return metrics.registry.value("rag_cache_lookups_total", cache=cache, outcome=outcome)


def test_cache_write_stores_the_verified_answer_in_redis_and_cache_read_returns_it_without_the_model():
    client = FakeRedis(Clock())
    svc, db, manager, metrics, llm = service(client)
    first = ask(svc)
    assert first.status == "answered" and len(llm.calls) == 1 and lookups(metrics, "miss") == 1
    assert len(manager.stores[NAME]) == 1 and any(key.startswith("ragcache:answer:e:") for key in client.data)
    second = ask(svc)
    assert lookups(metrics, "hit") == 1 and len(llm.calls) == 1  # served from Redis: the model was not called again
    assert second.model_dump(exclude={"trace_id", "from_cache"}) == first.model_dump(exclude={"trace_id", "from_cache"}) and second.trace_id != first.trace_id
    assert metrics.registry.value("rag_cache_writes_total", cache=NAME, outcome="stored") == 1


def test_a_second_api_process_with_the_same_secret_reads_what_the_first_wrote():
    client = FakeRedis(Clock())
    first_svc, db, _, _, first_llm = service(client)
    answer = ask(first_svc)
    second_svc, _, _, second_metrics, second_llm = service(client, db=db)  # another process: new manager, new key builder, same secret
    again = ask(second_svc)
    assert lookups(second_metrics, "hit") == 1 and len(second_llm.calls) == 0 and len(first_llm.calls) == 1
    assert again.model_dump(exclude={"trace_id", "from_cache"}) == answer.model_dump(exclude={"trace_id", "from_cache"})


def test_a_process_with_a_different_secret_cannot_read_or_open_the_entry():
    client = FakeRedis(Clock())
    first_svc, db, _, _, _ = service(client)
    ask(first_svc)
    config = cache_config(ops={**ANSWER_ONLY, "cache_backend": "redis"})
    other_svc, _, _, other_metrics, other_llm = service(client, db=db, keys=keys_for(config, secret=b"z" * 32))
    assert ask(other_svc).status == "answered" and lookups(other_metrics, "hit") == 0 and len(other_llm.calls) == 1


def test_an_entry_expires_by_ttl_and_the_expired_entry_is_a_miss_that_is_recomputed():
    clock = Clock()
    client = FakeRedis(clock)
    config = cache_config(ops={**ANSWER_ONLY, "cache_backend": "redis", "cache_ttl_seconds": 60})
    svc, db, manager, metrics, llm = service(client, config=config)
    ask(svc)
    clock.now += 59
    ask(svc)
    assert lookups(metrics, "hit") == 1 and len(llm.calls) == 1
    clock.now += 2  # now past the 60 s TTL
    result = ask(svc)
    assert result.status == "answered" and lookups(metrics, "hit") == 1 and lookups(metrics, "miss") == 2 and len(llm.calls) == 2


def test_redis_holds_no_readable_question_chunk_or_answer_text():
    client = FakeRedis(Clock())
    svc, _, manager, _, _ = service(client)
    ask(svc)
    dump = client.raw_dump().decode("latin-1")
    assert not any(secret in dump for secret in SECRETS) and SECRET_QUESTION not in dump and SECRET_SOURCE_1 not in dump


def test_an_unauthorised_user_never_gets_a_cached_answer_even_with_a_key_that_ignores_scope():
    class Blind(KeyBuilder):  # a deliberately broken key builder: only revalidation (the database check on every read) stands in the way
        def material(self, namespace, request, scope, language, live_state, extra=None):
            return super().material(namespace, RagRequest(question=request.question), user(), language, live_state, None)

    config = cache_config(ops={**ANSWER_ONLY, "cache_backend": "redis"})
    blind = Blind(config, secret=b"k" * 32, prompts={}, embedding_tag=lambda: "t", policy=lambda: "p")
    svc, db, _, metrics, _ = service(FakeRedis(Clock()), config=config, keys=blind)
    assert ask(svc).status == "answered"
    outsider = ask(svc, who=user(name="eve", access=AccessScope(folders=("clients/other",))))
    assert outsider.answer is None and outsider.citations == []
    assert metrics.registry.value("rag_cache_revalidation_failures_total", cache=NAME, reason="not_live_or_not_authorized") == 1
    assert lookups(metrics, "hit") == 0


def test_users_scopes_and_filters_do_not_share_redis_entries():
    svc, _, _, metrics, llm = service(FakeRedis(Clock()))
    ask(svc)
    ask(svc, who=user(name="bala"))
    ask(svc, who=user(access=AccessScope(folders=("clients/zephyr",))))
    ask(svc, filters={"court": "Elsewhere"})
    assert lookups(metrics, "hit") == 0 and len(llm.calls) == 4


def test_no_cached_answer_after_its_source_stops_being_live():
    svc, db, manager, metrics, llm = service(FakeRedis(Clock()))
    ask(svc)
    db.set(1, live=False)
    result = ask(svc)
    assert lookups(metrics, "hit") == 0 and all(c.chunk_id != 1 for c in result.citations) and len(llm.calls) == 2
    assert metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="live_state_changed") == 1


def test_the_existing_invalidation_methods_work_on_redis_entries():
    client = FakeRedis(Clock())
    svc, db, manager, metrics, llm = service(client)
    ask(svc)
    assert manager.invalidate("answer", document_ids=[99]) == {"answer": 0}  # an unrelated document leaves it alone
    assert len(manager.stores[NAME]) == 1
    assert manager.invalidate("answer", document_ids=[1]) == {"answer": 1} and len(manager.stores[NAME]) == 0
    ask(svc)
    assert manager.invalidate("answer", version_ids=[10]) == {"answer": 1}
    ask(svc)
    assert manager.invalidate("all") == {"query": 0, "answer": 1} and not any(key.startswith("ragcache:answer:e:") for key in client.data)
    assert lookups(metrics, "hit") == 0 and len(llm.calls) == 3


def test_a_revalidation_failure_deletes_the_redis_entry():
    svc, db, manager, metrics, llm = service(FakeRedis(Clock()))
    ask(svc)
    frozen = db.fingerprint()
    db.fingerprint = lambda frozen=frozen: frozen  # the fingerprint misses the change: only revalidation can catch it
    db.set(1, content="Completely different text now.")
    ask(svc)
    assert metrics.registry.value("rag_cache_revalidation_failures_total", cache=NAME, reason="quote") == 1 and lookups(metrics, "hit") == 0
    assert len(llm.calls) == 2


def test_the_query_cache_also_runs_on_redis_and_stores_only_ids_and_scores():
    client = FakeRedis(Clock())
    config = cache_config(ops={"answer_cache_enabled": False, "cache_backend": "redis"})
    svc, db, manager, metrics, llm = service(client, config=config)
    ask(svc)
    searches = db.searches
    ask(svc)
    assert db.searches == searches and lookups(metrics, "hit", "query") == 1  # the second question did not search again
    dump = client.raw_dump().decode("latin-1")
    assert any(key.startswith("ragcache:query:e:") for key in client.data) and SECRET_QUESTION not in dump and SECRET_SOURCE_1 not in dump


def test_a_redis_outage_never_breaks_answering():
    config = cache_config(ops={**ANSWER_ONLY, "cache_backend": "redis"})
    broken = {name: RedisCacheStore(BrokenRedis(), name, 10, 300) for name in ("query", "answer")}
    db, metrics = FakeDb(), RagMetrics()
    manager = CacheManager(config, metrics, keys=keys_for(config), live_state=db, checker=db, stores=broken)
    llm = FakeLlm(GOOD)
    svc = build(db, llm=llm, config=config, metrics=metrics, manager=manager)
    first, second = ask(svc), ask(svc)
    assert first.status == second.status == "answered" and len(llm.calls) == 2  # every request was computed normally
    assert lookups(metrics, "error") == 2 and lookups(metrics, "hit") == 0


def test_redis_going_down_in_the_middle_only_loses_the_speed_up():
    client = FakeRedis(Clock())
    svc, db, manager, metrics, llm = service(client)
    ask(svc)
    for store in manager.stores.values():
        store.client = BrokenRedis()
    answer = ask(svc)
    assert answer.status == "answered" and lookups(metrics, "error") == 1 and len(llm.calls) == 2
    manager.stats()  # the admin view reports the problem instead of failing
    assert manager.stats()["answer"]["error"] == "ConnectionError"


def test_the_admin_statistics_name_the_backend():
    svc, _, manager, _, _ = service(FakeRedis(Clock()))
    ask(svc)
    stats = manager.stats()["answer"]
    assert stats["backend"] == "redis" and stats["entries"] == 1 and stats["enabled"] is True and stats["ttl_seconds"] == 300
    json.dumps(stats)  # the admin endpoint returns it as JSON
