"""Claude as the answer model (RAG_LLM_PROVIDER=claude), tested with a FAKE API client: nothing is sent anywhere. The A3 checks still decide
what reaches the user, whichever model answers."""
import json
import logging
from types import SimpleNamespace

import anthropic
import pytest

from app.rag.generation.claude_llm import FALLBACK_BETA, ClaudeLlm, claude_schema, split_system
from app.rag.generation.llm_types import LlmBadReply, LlmError, LlmTimeout, LlmUnavailable
from app.rag.generation.providers import make_llm, model_name
from app.rag.generation.schema import answer_schema
from app.rag.metrics import RagMetrics
from app.rag.settings import RagSettings
from tests.a6_helpers import SECRET_CLAIM, SECRET_QUESTION, SECRET_QUOTE, SECRETS, FakeDb, ask, build
from tests.rag_answer_helpers import claim, model_json, settings

MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": SECRET_QUESTION}]


class FakeClient:
    def __init__(self, text="", stop_reason="end_turn", error=None):
        self.text, self.stop_reason, self.error, self.requests = text, stop_reason, error, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop_reason, model="claude-opus-5-5", usage=SimpleNamespace(input_tokens=120, output_tokens=40),
                               content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text)])


def claude_settings(**changes):
    return settings(llm_provider="claude", **changes)


def error(cls, status=None):
    instance = cls.__new__(cls)  # the SDK's own classes, without building HTTP objects
    if status is not None:
        instance.status_code = status
    return instance


def test_the_request_uses_opus_structured_output_effort_and_refusal_fallbacks():
    client = FakeClient(text=model_json([claim("x", ["S1"], "a quote long enough")]))
    schema = answer_schema(["S1", "S2"], claude_settings())
    ClaudeLlm(claude_settings(), client=client).chat(MESSAGES, schema)
    sent = client.requests[0]
    assert sent["model"] == "claude-opus-5-5" and sent["system"] == "rules" and sent["messages"] == [MESSAGES[1]]
    assert sent["output_config"]["effort"] == "medium" and sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["betas"] == [FALLBACK_BETA] and sent["fallbacks"] == "default" and sent["max_tokens"] == 16000
    assert "temperature" not in sent and "thinking" not in sent  # Opus 5.5 rejects sampling and disabled thinking
    sent_schema = json.dumps(sent["output_config"]["format"]["schema"])
    assert "minLength" not in sent_schema and "maxLength" not in sent_schema and "maxItems" not in sent_schema
    assert '"enum": ["S1", "S2"]' in sent_schema and '"additionalProperties": false' in sent_schema


def test_schema_and_message_helpers():
    assert claude_schema({"a": {"minLength": 3, "type": "string"}, "b": [{"maxItems": 2}]}) == {"a": {"type": "string"}, "b": [{}]}
    system, turns = split_system([{"role": "system", "content": "a"}, {"role": "system", "content": "b"}, {"role": "user", "content": "q"}])
    assert system == "a\n\nb" and turns == [{"role": "user", "content": "q"}]


def test_a_reply_is_read_from_the_text_block_with_token_counts():
    body = model_json([claim("x", ["S1"], "a quote long enough")])
    reply = ClaudeLlm(claude_settings(), client=FakeClient(text=body)).chat(MESSAGES, {})
    assert reply.text == body and reply.prompt_tokens == 120 and reply.output_tokens == 40 and reply.model == "claude-opus-5-5"


@pytest.mark.parametrize("client, code", [
    (FakeClient(text="{}", stop_reason="refusal"), "refused"),
    (FakeClient(text='{"status": "answ', stop_reason="max_tokens"), "truncated"),
    (FakeClient(text="  "), "empty_reply"),
    (FakeClient(text="not json"), "not_json"),
])
def test_a_refused_cut_off_empty_or_non_json_reply_is_a_bad_reply(client, code):
    with pytest.raises(LlmBadReply, match=code):
        ClaudeLlm(claude_settings(), client=client).chat(MESSAGES, {})


@pytest.mark.parametrize("raised, expected, code", [
    (error(anthropic.APITimeoutError), LlmTimeout, "timeout"),
    (error(anthropic.APIConnectionError), LlmUnavailable, "claude_unreachable"),
    (error(anthropic.AuthenticationError, 401), LlmUnavailable, "claude_credentials"),
    (error(anthropic.PermissionDeniedError, 403), LlmUnavailable, "claude_credentials"),
    (error(anthropic.RateLimitError, 429), LlmUnavailable, "claude_rate_limited"),
    (error(anthropic.InternalServerError, 529), LlmUnavailable, "claude_http_529"),
    (error(anthropic.BadRequestError, 400), LlmError, "claude_http_400"),
])
def test_api_errors_map_to_the_existing_refusal_codes(raised, expected, code):
    with pytest.raises(expected, match=code) as caught:
        ClaudeLlm(claude_settings(), client=FakeClient(error=raised)).chat(MESSAGES, {})
    assert type(caught.value) is expected


def test_the_provider_is_chosen_by_setting_and_claude_is_the_default(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    assert RagSettings().llm_provider == "claude"
    read = RagSettings.from_env({"RAG_LLM_PROVIDER": "claude", "RAG_CLAUDE_MODEL": "claude-sonnet-5-5", "RAG_CLAUDE_EFFORT": "high"})
    assert read.llm_provider == "claude" and read.claude_model == "claude-sonnet-5-5" and read.claude_effort == "high"
    from app.rag.generation.claude_code_llm import ClaudeCodeLlm
    assert isinstance(make_llm(read), ClaudeCodeLlm) and model_name(read) == "claude-sonnet-5-5"  # "claude" = subscription (team_pulse flow)
    assert isinstance(make_llm(read.model_copy(update={"llm_provider": "claude_api"})), ClaudeLlm)  # "claude_api" = API key
    assert isinstance(make_llm(RagSettings()), ClaudeCodeLlm) and model_name(RagSettings()) == RagSettings().claude_model
    with pytest.raises(Exception):
        RagSettings.from_env({"RAG_LLM_PROVIDER": "ollama"})  # no other provider exists


def test_claude_answers_still_pass_every_a3_check_and_nothing_is_logged(caplog):
    caplog.set_level(logging.DEBUG)
    config = claude_settings(ops={"metrics_enabled": True})
    metrics = RagMetrics()
    good = ClaudeLlm(config, client=FakeClient(text=model_json([claim(SECRET_CLAIM, ["S1"], SECRET_QUOTE)])))
    answer = ask(build(FakeDb(), llm=good, config=config, metrics=metrics))
    assert answer.status == "answered" and answer.citations and answer.model.model == "claude-opus-5-5"
    made_up = ClaudeLlm(config, client=FakeClient(text=model_json([claim(SECRET_CLAIM, ["S1"], "a quote that is in no source at all")])))
    refused = ask(build(FakeDb(), llm=made_up, config=config))
    assert refused.answer is None and refused.citations == []  # the exact-quote check is the same for Claude
    assert metrics.registry.rejections == 0  # the Claude model name is an allowed metric label
    assert [s for s in SECRETS if s in caplog.text] == []
