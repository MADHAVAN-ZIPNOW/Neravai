"""RAG_CACHE_BACKEND: memory by default; redis only with a valid stable secret AND a Redis that answers; otherwise the in-memory cache, with the
reason logged as a code and never a secret, an address or an error text. The cache switches are not touched by any of this."""
import logging

import pytest

from app.rag.cache import backend as backend_module
from app.rag.cache.backend import StoreChoice, build_stores
from app.rag.cache.keys import SECRET_ENV
from app.rag.cache.manager import CacheManager
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.cache.store import MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.settings import RagSettings, RagSettingsError
from tests.a6_helpers import FakeDb, cache_config, keys_for
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis

GOOD_SECRET = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
ENV = {SECRET_ENV: GOOD_SECRET}


@pytest.fixture(autouse=True)
def no_ambient_secret(monkeypatch):
    monkeypatch.delenv(SECRET_ENV, raising=False)


def config(backend="memory", **ops):
    return cache_config(ops={"cache_backend": backend, **ops})


def fake_client():
    return FakeRedis(Clock())


# ---- the setting ------------------------------------------------------------------------------------------------------------------------

def test_memory_is_the_default_and_the_cache_switches_stay_off():
    ops = RagSettings.from_env({}).ops
    assert ops.cache_backend == "memory" and not ops.cache_enabled and not ops.query_cache_enabled and not ops.answer_cache_enabled
    assert not ops.query_cache_on and not ops.answer_cache_on


@pytest.mark.parametrize("raw, expected", [("redis", "redis"), ("REDIS", "redis"), (" Memory ", "memory"), ("memory", "memory")])
def test_rag_cache_backend_is_read_from_the_environment(raw, expected):
    ops = RagSettings.from_env({"RAG_CACHE_BACKEND": raw}).ops
    assert ops.cache_backend == expected and not ops.cache_enabled  # choosing a backend never turns a cache on


def test_an_unknown_backend_is_refused_at_start_up_naming_the_variable():
    with pytest.raises(RagSettingsError) as refused:
        RagSettings.from_env({"RAG_CACHE_BACKEND": "memcached"})
    assert "RAG_CACHE_BACKEND" in str(refused.value)


def test_the_backend_is_not_part_of_the_cache_key_material():
    from app.rag.cache.keys import KeyBuilder
    a, b = (KeyBuilder(config(name), secret=b"k" * 32, prompts={}, embedding_tag=lambda: "t", policy=lambda: "p") for name in ("memory", "redis"))
    assert a.configuration() == b.configuration()


# ---- selecting the store ----------------------------------------------------------------------------------------------------------------

def test_memory_builds_memory_stores_and_never_asks_for_redis():
    asked = []
    choice = build_stores(config("memory"), ENV, client_factory=lambda: asked.append(1))
    assert choice.backend == "memory" and choice.reason is None and asked == []
    assert set(choice.stores) == {"query", "answer"} and all(isinstance(s, MemoryCacheStore) for s in choice.stores.values())


def test_redis_builds_redis_stores_on_one_shared_client_when_the_secret_is_valid_and_redis_answers():
    client = fake_client()
    choice = build_stores(config("redis", cache_ttl_seconds=120, cache_max_entries=50), ENV, client_factory=lambda: client)
    assert choice.backend == "redis" and choice.requested == "redis" and choice.reason is None
    assert all(isinstance(s, RedisCacheStore) and s.client is client and s.ttl_seconds == 120 and s.max_entries == 50 for s in choice.stores.values())
    assert "ping" in client.log  # reachability was checked before choosing it
    assert {s.name for s in choice.stores.values()} == {"query", "answer"}


@pytest.mark.parametrize("environ, reason", [({}, "secret_missing"), ({SECRET_ENV: ""}, "secret_missing"),
                                            ({SECRET_ENV: "too-short"}, "secret_invalid"), ({SECRET_ENV: "a" * 64}, "secret_invalid")])
def test_a_missing_or_invalid_secret_falls_back_to_memory_without_touching_redis(environ, reason, caplog):
    asked = []
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        choice = build_stores(config("redis"), environ, client_factory=lambda: asked.append(1))
    assert choice.backend == "memory" and choice.requested == "redis" and choice.reason == reason and asked == []
    assert all(isinstance(s, MemoryCacheStore) for s in choice.stores.values())
    assert "redis_cache_not_started" in caplog.text and reason in caplog.text and "too-short" not in caplog.text


def test_a_redis_that_is_down_falls_back_to_memory_and_the_log_has_no_address_or_password(caplog):
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        choice = build_stores(config("redis"), ENV, client_factory=lambda: BrokenRedis())  # ping fails
    assert choice.backend == "memory" and choice.reason == "redis_unavailable"
    assert "redis_unavailable" in caplog.text and "ConnectionError" in caplog.text
    assert "topsecret" not in caplog.text and "redis://" not in caplog.text and GOOD_SECRET not in caplog.text


def test_a_client_that_cannot_even_be_built_falls_back_to_memory(caplog):
    def broken_factory():
        raise ModuleNotFoundError("No module named 'redis' (redis://:topsecret@redis)")
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        choice = build_stores(config("redis"), ENV, client_factory=broken_factory)
    assert choice.backend == "memory" and choice.reason == "redis_unavailable" and "topsecret" not in caplog.text


# ---- the manager ------------------------------------------------------------------------------------------------------------------------

def manager_for(cfg, **parts):
    db = FakeDb()
    return CacheManager(cfg, RagMetrics(), live_state=db, checker=db, **parts)


def test_a_default_manager_uses_memory_and_says_so():
    manager = manager_for(config("memory"), keys=keys_for(config("memory")))
    assert manager.backend == "memory" and manager.backend_reason is None
    assert all(isinstance(s, MemoryCacheStore) for s in manager.stores.values())
    assert manager.stats()["answer"]["backend"] == "memory"


def test_a_manager_asked_for_redis_uses_it_with_the_environment_secret(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_SECRET)
    client = fake_client()
    monkeypatch.setattr(backend_module, "redis_client", lambda: client)
    manager = CacheManager(config("redis"), RagMetrics(), live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "redis" and manager.backend_reason is None and manager.keys.secret_source == "environment"
    assert all(isinstance(s, RedisCacheStore) for s in manager.stores.values())
    assert manager.stats()["answer"]["backend"] == "redis" and manager.stats()["answer"]["entries"] == 0


def test_a_manager_asked_for_redis_without_a_secret_runs_on_memory(monkeypatch):
    monkeypatch.setattr(backend_module, "redis_client", lambda: fake_client())
    manager = CacheManager(config("redis"), RagMetrics(), live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "memory" and manager.backend_reason == "secret_missing" and manager.keys.secret_source == "random"
    assert all(isinstance(s, MemoryCacheStore) for s in manager.stores.values())


def test_a_manager_asked_for_redis_with_redis_down_runs_on_memory(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_SECRET)
    monkeypatch.setattr(backend_module, "redis_client", lambda: BrokenRedis())
    manager = CacheManager(config("redis"), RagMetrics(), live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "memory" and manager.backend_reason == "redis_unavailable"


def test_redis_is_never_used_when_the_keys_are_not_reproducible(monkeypatch, caplog):
    """Defence in depth: whatever the selection said, a manager whose key builder uses a random secret does not share a cache."""
    from app.rag.cache.keys import KeyBuilder
    shared = build_stores(config("redis"), ENV, client_factory=fake_client)
    monkeypatch.setattr("app.rag.cache.manager.build_stores", lambda settings: shared)
    random_keys = KeyBuilder(config("redis"), prompts={}, embedding_tag=lambda: "t", policy=lambda: "p")  # no secret in the environment: random
    assert random_keys.secret_source == "random"
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        manager = CacheManager(config("redis"), RagMetrics(), keys=random_keys, live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "memory" and manager.backend_reason == "secret_not_in_use" and "secret_not_in_use" in caplog.text


def test_stores_given_explicitly_are_used_as_they_are():
    custom = {"query": MemoryCacheStore(5, 60), "answer": MemoryCacheStore(5, 60)}
    manager = manager_for(config("redis"), keys=keys_for(config("redis")), stores=custom)
    assert manager.stores is custom and manager.backend == "custom"


def test_the_manager_is_still_only_created_when_a_cache_switch_is_on():
    from tests.a6_helpers import build
    off = build(FakeDb(), config=cache_config(ops={"cache_enabled": False, "cache_backend": "redis"}))
    assert off.cache is None and off.answer_cache is None  # selecting redis does not switch caching on
