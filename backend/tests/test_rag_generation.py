"""The JSON schema, the Ollama client (with a fake transport) and the generate stage."""
import json
import logging
import socket
import urllib.error


import pytest

from app.rag.generation.ollama_llm import LlmBadReply, LlmError, LlmTimeout, LlmUnavailable, OllamaLlm
from app.rag.generation.schema import answer_schema
from tests.mini_jsonschema import errors as schema_errors
from tests.rag_answer_helpers import QUESTION, SOURCE_1, TWO_SOURCES, FakeLlm, GOOD_CLAIM, ask, claim, model_json, service, settings

MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": "question and sources"}]


def ollama(transport, **changes):
    return OllamaLlm(settings(**changes), transport=transport)


def reply_bytes(content=None, **extra):
    body = {"model": "gemma3:4b-it-q4_K_M", "message": {"role": "assistant", "content": content if content is not None else model_json()},
            "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 120, **extra}
    return json.dumps(body).encode()


# ---- the schema ----

def test_the_schema_fixes_the_reply_shape_and_the_order_the_model_fills_it_in():
    schema = answer_schema(["S1", "S2"], settings())
    assert schema["required"] == ["status", "refusal_reason", "claims", "conflicting_source_ids", "confidence"] and schema["additionalProperties"] is False
    assert list(schema["properties"])[:3] == ["status", "refusal_reason", "claims"]  # the model decides the status before it writes claims
    assert json.loads(json.dumps(schema)) == schema  # plain JSON: it is sent to Ollama as it is


def test_the_schema_only_allows_citing_the_sources_that_are_in_the_prompt():
    schema = answer_schema(["S1", "S2"], settings())
    assert not schema_errors(schema, json.loads(model_json([claim("t", ["S2"], "twelve chars!")])))
    assert schema_errors(schema, json.loads(model_json([claim("t", ["S3"], "twelve chars!")])))
    assert schema_errors(schema, json.loads(model_json(conflicts=["S9"])))


def test_every_citation_carries_its_own_quote_so_a_quote_cannot_be_joined_from_two_sources():
    schema = answer_schema(["S1", "S2"], settings())
    citation = schema["properties"]["claims"]["items"]["properties"]["citations"]["items"]
    assert citation["required"] == ["source_id", "quote"] and citation["additionalProperties"] is False
    two = {"text": "t", "citations": [{"source_id": "S1", "quote": "first quote here"}, {"source_id": "S2", "quote": "second quote here"}]}
    assert not schema_errors(schema, json.loads(model_json([two])))
    assert schema_errors(schema, json.loads(model_json([{"text": "t", "source_ids": ["S1"], "quote": "old shape quote"}])))  # the old shape is refused


def test_the_schema_limits_claims_quotes_and_citations_per_claim():
    schema = answer_schema(["S1"], settings(answer_max_claims=2, min_quote_chars=10))
    ok = claim("t", ["S1"], "ten chars!!")
    assert not schema_errors(schema, json.loads(model_json([ok, ok])))
    assert schema_errors(schema, json.loads(model_json([ok] * 3)))
    assert schema_errors(schema, json.loads(model_json([claim("t", ["S1"], "short")])))
    assert schema_errors(schema, json.loads(model_json([{"text": "t", "citations": []}])))
    assert schema_errors(schema, json.loads(model_json([claim("t", ["S1"] * 4, "ten chars!!")])))
    assert schema_errors(schema, json.loads(model_json([{"text": "", "citations": ok["citations"]}])))
    assert schema_errors(schema, {**json.loads(model_json()), "extra": 1})
    assert schema_errors(schema, {"status": "answered"})


# ---- the Ollama client ----

def test_the_request_asks_for_structured_json_with_a_fixed_seed_and_the_configured_limits():
    seen = {}

    def transport(method, url, body, timeout):
        seen.update(method=method, url=url, body=json.loads(body), timeout=timeout)
        return reply_bytes()
    schema = answer_schema(["S1"], settings())
    reply = ollama(transport, llm_base_url="http://ollama.local:11434/", llm_timeout_s=77, llm_seed=11).chat(MESSAGES, schema)
    body = seen["body"]
    assert (seen["method"], seen["url"], seen["timeout"]) == ("POST", "http://ollama.local:11434/api/chat", 77.0)
    assert body["model"] == "gemma3:4b-it-q4_K_M" and body["stream"] is False and body["format"] == schema and body["messages"] == MESSAGES
    assert body["options"] == {"temperature": 0, "seed": 11, "num_ctx": 4096, "num_predict": 640}
    assert (reply.prompt_tokens, reply.output_tokens, reply.model) == (900, 120, "gemma3:4b-it-q4_K_M") and reply.latency_ms >= 0


def test_the_base_url_falls_back_to_the_environment_then_to_localhost(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
    assert OllamaLlm(settings()).base_url == "http://host.docker.internal:11434"
    monkeypatch.delenv("OLLAMA_BASE_URL")
    assert OllamaLlm(settings()).base_url == "http://localhost:11434"


@pytest.mark.parametrize("raised, expected", [
    (urllib.error.HTTPError("u", 404, "nf", {}, None), LlmUnavailable),
    (urllib.error.HTTPError("u", 500, "err", {}, None), LlmError),
    (urllib.error.URLError("refused"), LlmUnavailable),
    (ConnectionRefusedError(), LlmUnavailable),
    (socket.timeout(), LlmTimeout),
    (TimeoutError(), LlmTimeout),
    (urllib.error.URLError(socket.timeout()), LlmTimeout),
])
def test_transport_errors_become_typed_errors_without_any_message_text(raised, expected):
    def transport(*args):
        raise raised
    with pytest.raises(expected) as caught:
        ollama(transport).chat(MESSAGES, {})
    assert "question" not in str(caught.value) and caught.value.__cause__ is None


@pytest.mark.parametrize("raw", [b"not json", json.dumps({"no": "message"}).encode(), reply_bytes(content="  "),
                                 reply_bytes(done_reason="length")])
def test_replies_that_are_not_complete_are_rejected(raw):
    with pytest.raises(LlmBadReply):
        ollama(lambda *a: raw).chat(MESSAGES, {})


# ---- the generate stage ----

def test_a_good_reply_is_parsed_into_the_context_with_the_prompt_version_and_token_counts():
    from app.rag.models import RagContext, RagRequest
    from tests.rag_answer_helpers import scope
    svc = service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM], confidence="high")))
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    generation = ctx.generation
    assert generation.output.claims[0].source_ids == ("S1",) and generation.output.confidence == "high"
    assert (generation.model, generation.prompt_version, generation.prompt_tokens, generation.output_tokens) == ("fake-gemma", "v1", 111, 22)
    assert len(generation.prompt_hash) == 16


def test_the_prompt_is_checked_against_the_window_before_the_model_is_called():
    from app.rag.prompting.assemble import PromptBundle
    llm = FakeLlm(model_json([GOOD_CLAIM]))
    svc = service(TWO_SOURCES, llm)
    stage = next(s for s in svc.runner.stages if s.name == "generate")
    real_build = stage.assembler.build
    stage.assembler.build = lambda *a, **k: PromptBundle(**{**real_build(*a, **k).__dict__, "prompt_tokens": 4096})  # a prompt that overflows the window
    result = ask(svc)
    assert result.status == "unavailable" and result.answer is None and llm.calls == []


def test_an_unreachable_model_marks_the_answer_degraded_and_refuses():
    result = ask(service(TWO_SOURCES, FakeLlm(LlmUnavailable("ollama_unreachable"))))
    assert result.status == "unavailable" and result.retrieval.degraded and result.answer is None


def test_a_timeout_and_a_cut_off_reply_are_refusals_with_different_codes():
    timed_out = ask(service(TWO_SOURCES, FakeLlm(LlmTimeout("timeout"))))
    cut_off = ask(service(TWO_SOURCES, FakeLlm(LlmBadReply("truncated"))))
    assert timed_out.status == cut_off.status == "unavailable"
    assert timed_out.refusal.reason != cut_off.refusal.reason


def test_the_model_text_is_never_logged_even_when_it_is_invalid(caplog):
    with caplog.at_level(logging.DEBUG):
        ask(service(TWO_SOURCES, FakeLlm('{"claims": "Rajan secret 99,999"}')), "What about Rajan confidential matter?")
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "Rajan" not in logged and "99,999" not in logged and SOURCE_1[:20] not in logged
