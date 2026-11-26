"""Stable cache-key secret: RAG_CACHE_KEY_SECRET gives the same keys in every KeyBuilder (every process, every restart); without it the keys use a
random per-process secret as before; a shared Redis cache is never started on a missing or invalid secret."""
import base64
import logging

import pytest

from app.rag.cache import keys as keys_module
from app.rag.cache.keys import (CacheSecretError, KeyBuilder, SECRET_ENV, choose_cache_backend, decode_secret, secret_from_env)
from app.rag.models import RagRequest
from tests.a6_helpers import SECRET_QUESTION, cache_config, user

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
