"""A6 step 1: cache keys and sealed values. Two requests may share an entry only when every input that can change the result is the same,
and a key or a stored value never holds readable question, filter, answer or entity text."""
import pytest

from app.rag.cache import keys as keys_module
from app.rag.cache.sealing import SealError, open_sealed, seal
from app.rag.models import HistoryTurn, RagRequest
from app.rag.ops.settings import OpsSettings
from app.rag.settings import RagSettings, RagSettingsError
from app.search.access import UNRESTRICTED, AccessScope
from tests.a6_helpers import SECRET_QUESTION, cache_config, keys_for, user

STATE = "live-state-1"
BASE = RagRequest(question=SECRET_QUESTION, filters={"court": "Marrowvale"})


def key(config=None, request=BASE, who=None, state=STATE, language="english", namespace="answer", extra=None, **builder):
    config = config or cache_config()
    return keys_for(config, **builder).key_for(namespace, request, who or user(), language, state, extra).key


def test_the_same_inputs_give_the_same_key_and_any_whitespace_difference_does_not_matter():
    assert key() == key()
    spaced = RagRequest(question="  When did   Zephyrine Quillfeather file the Brontide writ petition? ", filters={"court": "Marrowvale"})
    assert key(request=spaced) == key()


@pytest.mark.parametrize("name, change", [
    ("question", {"request": RagRequest(question=SECRET_QUESTION + " again", filters={"court": "Marrowvale"})}),
    ("question case is kept", {"request": RagRequest(question=SECRET_QUESTION.lower(), filters={"court": "Marrowvale"})}),
    ("language", {"language": "tamil"}),
    ("history", {"request": BASE.model_copy(update={"history": [HistoryTurn(role="user", content="earlier")]})}),
    ("caller filters", {"request": RagRequest(question=SECRET_QUESTION, filters={"court": "Elsewhere"})}),
    ("no caller filters", {"request": RagRequest(question=SECRET_QUESTION)}),
    ("user", {"who": user(name="bala")}),
    ("role", {"who": user(role="admin")}),
    ("client folder (AccessScope)", {"who": user(access=AccessScope(folders=("clients/zephyr",)))}),
    ("case-number scope", {"who": user(access=AccessScope(case_numbers=("WP 1/2025",)))}),
    ("document scope", {"who": user(access=AccessScope(document_ids=(7,)))}),
    ("live-version state", {"state": "live-state-2"}),
    ("namespace", {"namespace": "query"}),
    ("query plan", {"extra": {"plan": ["q0"]}}),
    ("prompt content hash", {"prompts": {"answer": "v1:cccc", "query_intelligence": "v1:bbbb"}}),
    ("query prompt", {"prompts": {"answer": "v1:aaaa", "query_intelligence": "v2:bbbb"}}),
    ("embedding model tag", {"embedding_tag": lambda: "e5-base-v2"}),
    ("access-rules policy", {"policy": lambda: "policy-2"}),
])
def test_every_input_that_can_change_a_result_changes_the_key(name, change):
    assert key(**change) != key(), name


@pytest.mark.parametrize("name, settings_change", [
    ("model name", {"llm_model": "gemma3:12b"}),
    ("model seed", {"llm_seed": 8}),
    ("model window", {"llm_num_ctx": 8192}),
    ("answer length", {"llm_max_output_tokens": 512}),
    ("prompt version", {"prompt_version": "v2"}),
    ("token budget", {"evidence_token_budget": 1500}),
    ("retrieval top_k", {"search_top_k": 20}),
    ("retrieval plan", {"search_plan": ("dense", "bm25")}),
    ("diversity cap", {"max_chunks_per_document": 2}),
    ("sufficiency threshold", {"min_term_coverage": 0.7}),
    ("refusal policy: advice", {"allow_legal_advice": True}),
    ("refusal policy: confidence ceiling", {"max_confidence": "low"}),
    ("quote length", {"min_quote_chars": 20}),
    ("reranker on", {"rerank_enabled": True}),
    ("query intelligence", {"query": {"rewrite_enabled": False}}),
    ("quality: compression", {"quality": {"compression_enabled": True}}),
    ("quality: reranker model", {"quality": {"rerank_model": "heuristic"}}),
])
def test_every_configuration_change_gives_a_different_key(name, settings_change):
    assert key(config=cache_config(**settings_change)) != key(), name


def test_two_restricted_scopes_that_differ_in_only_one_part_get_different_keys():
    """Compared with another restricted scope, not with the unrestricted default (whose flag alone would make the keys differ)."""
    base = AccessScope(folders=("clients/a",), case_numbers=("WP 1/2025",), document_ids=(7,))
    variants = (AccessScope(folders=("clients/b",), case_numbers=("WP 1/2025",), document_ids=(7,)),
                AccessScope(folders=("clients/a",), case_numbers=("WP 2/2025",), document_ids=(7,)),
                AccessScope(folders=("clients/a",), case_numbers=("WP 1/2025",), document_ids=(8,)))
    for variant in variants:
        assert key(who=user(access=variant)) != key(who=user(access=base)), variant


def test_operations_settings_do_not_split_the_cache():
    assert key(config=cache_config(ops={"cache_ttl_seconds": 60, "tracing_enabled": False})) == key()


def test_a_different_api_contract_version_gives_a_different_key(monkeypatch):
    before = key()
    monkeypatch.setattr(keys_module, "API_CONTRACT_VERSION", "rag-answers.v2")
    assert key() != before


def test_a_different_process_secret_gives_a_different_key():
    assert key(secret=b"z" * 32) != key()


def test_the_key_and_its_repr_hold_no_question_filter_or_user_text():
    built = keys_for(cache_config()).key_for("answer", BASE, user(name="zephyrine"), "english", STATE)
    for text in ("Zephyrine", "zephyrine", "Brontide", "Marrowvale", "petition"):
        assert text not in built.key and text not in repr(built)
    assert len(built.key) == 64 and int(built.key, 16) >= 0  # an HMAC-SHA256, hex
    assert built.seal_key.hex() not in repr(built)


def test_a_sealed_value_opens_only_with_its_own_key_and_detects_tampering():
    k1 = keys_for(cache_config()).key_for("answer", BASE, user(), "english", STATE)
    k2 = keys_for(cache_config()).key_for("answer", BASE, user(name="bala"), "english", STATE)
    sealed = seal(k1.seal_key, b"Zephyrine Quillfeather answer")
    assert b"Zephyrine" not in sealed and open_sealed(k1.seal_key, sealed) == b"Zephyrine Quillfeather answer"
    with pytest.raises(SealError):
        open_sealed(k2.seal_key, sealed)
    tampered = sealed[:20] + bytes([sealed[20] ^ 1]) + sealed[21:]
    with pytest.raises(SealError):
        open_sealed(k1.seal_key, tampered)
    with pytest.raises(SealError):
        open_sealed(k1.seal_key, sealed[:30])
    assert seal(k1.seal_key, b"same") != seal(k1.seal_key, b"same")  # a fresh nonce every time


def test_caching_is_off_by_default_and_sensitive_data_cannot_be_switched_on():
    ops = RagSettings().ops
    assert not ops.cache_enabled and not ops.query_cache_on and not ops.answer_cache_on
    assert ops.tracing_enabled and ops.metrics_enabled and ops.cache_ttl_seconds == 300 and ops.cache_max_entries == 1000
    assert ops.cache_revalidate_on_read and not ops.trace_sensitive_data and not ops.metric_sensitive_data
    assert not OpsSettings(query_cache_enabled=True).query_cache_on  # a cache needs the master switch too
    for name in ("RAG_TRACE_SENSITIVE_DATA", "RAG_METRIC_SENSITIVE_DATA"):
        with pytest.raises(RagSettingsError, match=name):
            RagSettings.from_env({name: "true"})
    with pytest.raises(RagSettingsError, match="RAG_CACHE_REVALIDATE_ON_READ"):
        RagSettings.from_env({"RAG_CACHE_REVALIDATE_ON_READ": "false"})
    with pytest.raises(RagSettingsError, match="RAG_CACHE_TTL_SECONDS"):
        RagSettings.from_env({"RAG_CACHE_TTL_SECONDS": "86400"})
    read = RagSettings.from_env({"RAG_CACHE_ENABLED": "true", "RAG_ANSWER_CACHE_ENABLED": "true", "RAG_CACHE_MAX_ENTRIES": "50"}).ops
    assert read.answer_cache_on and not read.query_cache_on and read.cache_max_entries == 50
    assert UNRESTRICTED.unrestricted
