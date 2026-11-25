"""RAG settings: the approved defaults, environment reading, and refusal to start on a bad value."""
import pytest
from pydantic import ValidationError

from app.rag.settings import DEFAULT_PLAN, HARD_MAX_REFINEMENTS, KNOWN_METHODS, RagSettings, RagSettingsError


def test_the_defaults_are_the_approved_decisions():
    s = RagSettings()
    assert s.search_plan == ("dense", "bm25", "metadata_dense", "metadata_bm25") == DEFAULT_PLAN
    assert "colbert" not in s.search_plan and "multivector" not in s.search_plan  # implemented, but off by default
    assert (s.max_chunks_per_document, s.evidence_max_chunks, s.evidence_token_budget) == (3, 8, 2700)
    assert (s.search_timeout_ms, s.retrieval_deadline_ms, s.retry_max) == (1200, 2000, 1)
    assert (s.breaker_failures, s.breaker_window_s, s.breaker_open_s) == (5, 30, 20)
    assert s.max_refinements == HARD_MAX_REFINEMENTS == 1 and s.refinement_enabled is False  # A4: one round at most, off by default
    assert s.rerank_enabled is False and s.endpoint_enabled is False and s.endpoint_audit_enabled is True
    assert s.as_of_enabled is True and s.table_accept_equivalent is False and s.authority_max_boost == 0.25
    assert s.document_type_caps == {} and s.document_type_max_chunks == {} and s.document_type_weights == {}  # neutral until evaluation decides
    assert sum(s.authority_weights.values()) == pytest.approx(1.0)


def test_variables_are_read_from_the_environment_and_blank_ones_are_ignored():
    s = RagSettings.from_env({
        "RAG_SEARCH_PLAN": "dense, bm25", "RAG_MAX_CHUNKS_PER_DOCUMENT": "2", "RAG_DOCUMENT_TYPE_MAX_CHUNKS": '{"land_record": 3}',
        "RAG_DOCUMENT_TYPE_CAPS": '{"land_record": 1}', "RAG_DOCUMENT_TYPE_WEIGHTS": '{"judgment_order": 1.5}',
        "RAG_FALLBACK_MAP": '{"dense": ["bm25"]}', "RAG_ENDPOINT_ENABLED": "TRUE", "RAG_RERANK_ENABLED": "no", "RAG_SEARCH_TIMEOUT_MS": "  900 ",
        "RAG_RETRY_MAX": "", "RAG_AUTHORITY_MAX_BOOST": "0.1"})
    assert s.search_plan == ("dense", "bm25") and s.max_chunks_per_document == 2 and s.search_timeout_ms == 900
    assert s.document_type_max_chunks == {"land_record": 3} and s.document_type_caps == {"land_record": 1}
    assert s.document_type_weights == {"judgment_order": 1.5} and s.fallback_map == {"dense": ("bm25",)}
    assert s.endpoint_enabled is True and s.rerank_enabled is False and s.retry_max == 1 and s.authority_max_boost == 0.1
    assert RagSettings.from_env({}) == RagSettings()


def test_the_process_environment_is_read_when_none_is_given(monkeypatch):
    monkeypatch.setenv("RAG_EVIDENCE_MAX_CHUNKS", "6")
    assert RagSettings.from_env().evidence_max_chunks == 6


def test_every_bad_value_is_named_in_one_start_up_error():
    with pytest.raises(RagSettingsError) as error:
        RagSettings.from_env({"RAG_SEARCH_TOP_K": "many", "RAG_ENDPOINT_ENABLED": "maybe", "RAG_DOCUMENT_TYPE_CAPS": "[1]",
                              "RAG_SEARCH_TIMEOUT_MS": "5", "RAG_SEARCH_PLAN": "dense,teleport", "RAG_MAX_REFINEMENTS": "3"})
    message = str(error.value)
    for name in ("RAG_SEARCH_TOP_K", "RAG_ENDPOINT_ENABLED", "RAG_DOCUMENT_TYPE_CAPS"):  # unreadable values
        assert name in message
    with pytest.raises(RagSettingsError) as error:
        RagSettings.from_env({"RAG_SEARCH_TIMEOUT_MS": "5", "RAG_SEARCH_PLAN": "dense,teleport", "RAG_MAX_REFINEMENTS": "3"})
    for name in ("RAG_SEARCH_TIMEOUT_MS", "RAG_SEARCH_PLAN", "RAG_MAX_REFINEMENTS"):  # values out of range or unknown
        assert name in str(error.value)


def test_refinement_can_never_exceed_one_round():
    assert RagSettings(max_refinements=0).max_refinements == 0 and RagSettings(max_refinements=1).max_refinements == 1
    with pytest.raises(ValidationError):
        RagSettings(max_refinements=2)


def test_the_endpoint_cannot_be_enabled_without_audit_logging():
    with pytest.raises(ValidationError, match="audit logging"):
        RagSettings(endpoint_enabled=True, endpoint_audit_enabled=False)
    assert RagSettings(endpoint_enabled=True).endpoint_audit_enabled is True
    with pytest.raises(RagSettingsError, match="audit"):
        RagSettings.from_env({"RAG_ENDPOINT_ENABLED": "true", "RAG_ENDPOINT_AUDIT_ENABLED": "false"})


@pytest.mark.parametrize("bad", [
    {"search_plan": ()}, {"search_plan": ("dense", "dense")}, {"search_plan": ("dense", "nonsense")},
    {"fallback_map": {"dense": ("nonsense",)}}, {"fallback_map": {"nonsense": ("dense",)}},
    {"document_type_caps": {"land_record": 0}}, {"document_type_max_chunks": {"land_record": -1}},
    {"document_type_weights": {"land_record": 0}}, {"document_type_weights": {"land_record": 11}},
    {"authority_weights": {"a": 0.0, "b": 0.0}}, {"authority_weights": {"a": -1.0, "b": 2.0}},
    {"total_retrieval_budget_ms": 1000, "retrieval_deadline_ms": 2000}, {"evidence_max_chunks": 1, "min_evidence_chunks": 2},
    {"max_chunks_per_document": 0}, {"search_top_k": 101}, {"retry_max": 4}, {"min_term_coverage": 1.5}, {"evidence_token_budget": 10},
])
def test_values_that_do_not_make_sense_are_refused(bad):
    with pytest.raises(ValidationError):
        RagSettings(**bad)


def test_colbert_and_multivector_can_be_named_but_are_not_in_the_default_plan():
    assert {"colbert", "multivector"} <= set(KNOWN_METHODS)
    assert RagSettings(search_plan=("dense", "colbert")).search_plan == ("dense", "colbert")


def test_a_per_type_cap_overrides_the_general_cap_and_weights_default_to_neutral():
    s = RagSettings(max_chunks_per_document=3, document_type_caps={"land_record": 1}, document_type_weights={"judgment_order": 2.0})
    assert (s.cap_for("land_record"), s.cap_for("petition"), s.cap_for(None)) == (1, 3, 3)
    assert (s.weight_for("judgment_order"), s.weight_for("petition"), s.weight_for(None)) == (2.0, 1.0, 1.0)


def test_settings_cannot_be_changed_after_start_up():
    with pytest.raises(ValidationError):
        RagSettings().search_top_k = 5


# ---- answer generation settings (A3) ----

def test_the_generation_defaults_are_claude_with_a_window_for_the_prompt_and_answer():
    s = RagSettings()
    assert (s.llm_provider, s.claude_model, s.llm_num_ctx, s.llm_max_output_tokens, s.prompt_version, s.allow_legal_advice) == ("claude", "claude-opus-5-5", 4096, 640, "v1", False)
    assert (s.answer_max_claims, s.max_confidence, s.llm_max_concurrent) == (3, "medium", 1)
    assert s.tokenizer_path == "/models/hub/models--intfloat--multilingual-e5-base"


def test_generation_variables_are_read_from_the_environment():
    s = RagSettings.from_env({"RAG_CLAUDE_MODEL": "claude-sonnet-5-5", "RAG_LLM_NUM_CTX": "8192", "RAG_PROMPT_VERSION": "v2", "RAG_ALLOW_LEGAL_ADVICE": "true",
                              "RAG_MAX_CONFIDENCE": "high", "RAG_ANSWER_MAX_CLAIMS": "5", "RAG_TOKENIZER_PATH": "/x"})
    assert (s.claude_model, s.llm_num_ctx, s.prompt_version, s.allow_legal_advice, s.max_confidence, s.answer_max_claims, s.tokenizer_path) == (
        "claude-sonnet-5-5", 8192, "v2", True, "high", 5, "/x")


@pytest.mark.parametrize("env", [{"RAG_PROMPT_VERSION": "../v1"}, {"RAG_PROMPT_VERSION": "V1"}, {"RAG_MAX_CONFIDENCE": "certain"},
                                 {"RAG_LLM_NUM_CTX": "1100", "RAG_LLM_MAX_OUTPUT_TOKENS": "640"}, {"RAG_LLM_NUM_CTX": "512"}, {"RAG_ANSWER_MAX_CLAIMS": "0"},
                                 {"RAG_LLM_MAX_CONCURRENT": "0"}])
def test_unsafe_or_inconsistent_generation_settings_stop_start_up(env):
    with pytest.raises(RagSettingsError):
        RagSettings.from_env(env)
