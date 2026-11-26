"""The existing answer cache and query cache running on the Redis store, through the real service: cache write after a verified answer, cache read with
revalidation, sharing between API processes, expiry, authorisation, invalidation and a Redis outage that must not break answering."""
import json

from app.rag.cache.answer_cache import NAME
from app.rag.cache.keys import KeyBuilder
from app.rag.cache.manager import CacheManager
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest
from app.search.access import AccessScope
from tests.a6_helpers import GOOD, SECRET_QUESTION, SECRET_SOURCE_1, SECRETS, FakeDb, ask, build, cache_config, keys_for, user
from tests.rag_answer_helpers import FakeLlm
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis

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
