"""Stable cache-key secret: RAG_CACHE_KEY_SECRET gives the same keys in every KeyBuilder (every process, every restart); without it the keys use a
random per-process secret as before; a shared Redis cache is never started on a missing or invalid secret.

Also here, because it is decided by that secret: RAG_CACHE_BACKEND. Memory by default; redis only with a valid stable secret AND a Redis that answers;
otherwise the in-memory cache, with the reason logged as a code and never a secret, an address or an error text. The cache switches are not touched by
any of this."""
import base64
import logging

import pytest

from app.rag.cache import keys as keys_module
from app.rag.cache import manager as manager_module
from app.rag.cache.keys import (CacheSecretError, KeyBuilder, SECRET_ENV, choose_cache_backend, decode_secret, secret_from_env)
from app.rag.cache.manager import CacheManager, StoreChoice, build_stores
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.cache.store import MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest
from app.rag.settings import RagSettings, RagSettingsError
from tests.a6_helpers import SECRET_QUESTION, FakeDb, cache_config, keys_for, user
from tests.redis_fakes import BrokenRedis, Clock, FakeRedis

GOOD_HEX = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"  # 32 bytes
OTHER_HEX = "ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100"
REQUEST = RagRequest(question=SECRET_QUESTION)
PARTS = {"prompts": {"answer": "v1:aaaa", "query_intelligence": "v1:bbbb"}, "embedding_tag": lambda: "e5-base-v1", "policy": lambda: "policy-1"}


def builder(**changes) -> KeyBuilder:
    return KeyBuilder(cache_config(), **{**PARTS, **changes})


def key_of(instance: KeyBuilder) -> str:
    return instance.key_for("answer", REQUEST, user(), "english", "live-state-1").key


@pytest.fixture(autouse=True)
def no_ambient_secret(monkeypatch):
    monkeypatch.delenv(SECRET_ENV, raising=False)


# ---- validation -------------------------------------------------------------------------------------------------------------------------

def test_a_64_character_hex_secret_is_accepted_as_32_bytes():
    assert decode_secret(GOOD_HEX) == bytes.fromhex(GOOD_HEX)


@pytest.mark.parametrize("encode", [base64.b64encode, base64.urlsafe_b64encode, lambda b: base64.b64encode(b).rstrip(b"=")])
def test_base64_in_any_common_form_is_accepted(encode):
    raw = bytes(range(7, 7 + 40))
    assert decode_secret(encode(raw).decode()) == raw


def test_surrounding_whitespace_is_ignored():
    assert decode_secret(f"  {GOOD_HEX}\n") == bytes.fromhex(GOOD_HEX)


@pytest.mark.parametrize("raw", [
    "short",
    "00112233445566778899aabbccddeeff",            # only 16 bytes
    GOOD_HEX[:-2],                                  # 31 bytes
    "a" * 64,                                       # long enough but one repeated byte: no key material
    "00" * 32,
    "change-me",
    "this is a pass phrase and not key material!",  # not hex or base64
    "zz" * 40,
])
def test_a_short_repetitive_or_unencoded_secret_is_refused(raw):
    with pytest.raises(CacheSecretError) as refused:
        decode_secret(raw)
    assert refused.value.code == "secret_invalid"


def test_an_error_never_contains_the_secret_value():
    for raw in ("00112233", "tooshort-but-secret-value", "a" * 64):
        with pytest.raises(CacheSecretError) as refused:
            decode_secret(raw)
        assert raw not in str(refused.value)


def test_unset_and_blank_mean_no_secret_while_a_bad_value_raises():
    assert secret_from_env({}) is None
    assert secret_from_env({SECRET_ENV: "   "}) is None
    assert secret_from_env({SECRET_ENV: GOOD_HEX}) == bytes.fromhex(GOOD_HEX)
    with pytest.raises(CacheSecretError):
        secret_from_env({SECRET_ENV: "abcd"})


# ---- consistent keys --------------------------------------------------------------------------------------------------------------------

def test_two_builders_with_the_same_environment_secret_make_the_same_key_and_seal_key(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    first, second = builder(), builder()
    assert first.secret_source == second.secret_source == "environment"
    a = first.key_for("answer", REQUEST, user(), "english", "live-state-1")
    b = second.key_for("answer", REQUEST, user(), "english", "live-state-1")
    assert a.key == b.key and a.seal_key == b.seal_key


def test_a_different_secret_makes_a_different_key(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    first = key_of(builder())
    monkeypatch.setenv(SECRET_ENV, OTHER_HEX)
    assert key_of(builder()) != first


def test_an_entry_sealed_under_one_builder_opens_under_another_with_the_same_secret(monkeypatch):
    from app.rag.cache.sealing import open_sealed, seal
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    written = builder().key_for("answer", REQUEST, user(), "english", "live-state-1")
    read = builder().key_for("answer", REQUEST, user(), "english", "live-state-1")
    assert open_sealed(read.seal_key, seal(written.seal_key, b"verified answer")) == b"verified answer"


def test_the_key_still_depends_on_the_request_when_the_secret_is_stable(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    instance = builder()
    other_user = instance.key_for("answer", REQUEST, user(name="bala"), "english", "live-state-1").key
    assert other_user != key_of(instance)


def test_the_secret_is_not_part_of_the_key_material_or_the_representation(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    instance = builder()
    material = instance.material("answer", REQUEST, user(), "english", "live-state-1")
    assert GOOD_HEX not in str(material) and GOOD_HEX not in repr(instance.key_for("answer", REQUEST, user(), "english", "live-state-1"))


# ---- the random fallback (in-memory cache) ----------------------------------------------------------------------------------------------

def test_without_a_secret_each_builder_uses_its_own_random_secret():
    first, second = builder(), builder()
    assert first.secret_source == second.secret_source == "random"
    assert key_of(first) != key_of(second)
    assert key_of(first) == key_of(first)  # still stable inside one process


def test_an_explicit_secret_still_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_HEX)
    assert builder(secret=b"k" * 32).secret_source == "argument"
    assert key_of(builder(secret=b"k" * 32)) == key_of(builder(secret=b"k" * 32))
    assert key_of(builder(secret=b"k" * 32)) != key_of(builder())


def test_an_invalid_secret_falls_back_to_random_for_the_memory_cache_and_is_logged_without_the_value(monkeypatch, caplog):
    monkeypatch.setenv(SECRET_ENV, "not-key-material-at-all")
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        instance = builder()
    assert instance.secret_source == "random"
    assert "key_secret_ignored" in caplog.text and "not-key-material-at-all" not in caplog.text


# ---- backend choice ---------------------------------------------------------------------------------------------------------------------

def test_redis_is_granted_only_with_a_valid_secret():
    assert choose_cache_backend("redis", {SECRET_ENV: GOOD_HEX}) == ("redis", None)
    assert choose_cache_backend("REDIS ", {SECRET_ENV: GOOD_HEX}) == ("redis", None)


@pytest.mark.parametrize("environ, reason", [({}, "secret_missing"), ({SECRET_ENV: "  "}, "secret_missing"),
                                            ({SECRET_ENV: "abcd"}, "secret_invalid"), ({SECRET_ENV: "a" * 64}, "secret_invalid")])
def test_redis_falls_back_to_memory_without_a_usable_secret(environ, reason, caplog):
    with caplog.at_level(logging.ERROR, logger="rag.cache"):
        assert choose_cache_backend("redis", environ) == ("memory", reason)
    assert "redis_cache_not_started" in caplog.text and "abcd" not in caplog.text


@pytest.mark.parametrize("requested", ["memory", "", None, "something-else"])
def test_memory_never_needs_a_secret(requested):
    assert choose_cache_backend(requested, {}) == ("memory", None)


def test_the_module_exposes_the_environment_name_the_docs_use():
    assert keys_module.SECRET_ENV == "RAG_CACHE_KEY_SECRET" and keys_module.MIN_SECRET_BYTES == 32


# ---- RAG_CACHE_BACKEND: which store backs the caches ----------------------------------------------------------------------------------------

GOOD_SECRET = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
ENV = {SECRET_ENV: GOOD_SECRET}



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
    monkeypatch.setattr(manager_module, "redis_client", lambda: client)
    manager = CacheManager(config("redis"), RagMetrics(), live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "redis" and manager.backend_reason is None and manager.keys.secret_source == "environment"
    assert all(isinstance(s, RedisCacheStore) for s in manager.stores.values())
    assert manager.stats()["answer"]["backend"] == "redis" and manager.stats()["answer"]["entries"] == 0


def test_a_manager_asked_for_redis_without_a_secret_runs_on_memory(monkeypatch):
    monkeypatch.setattr(manager_module, "redis_client", lambda: fake_client())
    manager = CacheManager(config("redis"), RagMetrics(), live_state=FakeDb(), checker=FakeDb())
    assert manager.backend == "memory" and manager.backend_reason == "secret_missing" and manager.keys.secret_source == "random"
    assert all(isinstance(s, MemoryCacheStore) for s in manager.stores.values())


def test_a_manager_asked_for_redis_with_redis_down_runs_on_memory(monkeypatch):
    monkeypatch.setenv(SECRET_ENV, GOOD_SECRET)
    monkeypatch.setattr(manager_module, "redis_client", lambda: BrokenRedis())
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
