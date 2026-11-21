"""Claude with a SUBSCRIPTION login through the Claude Agent SDK (RAG_LLM_PROVIDER=claude, the team_pulse flow), tested with a FAKE query
function: nothing is sent anywhere and no CLI is started."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.rag.generation.claude_code_llm import MAX_TURNS, ClaudeCodeLlm
from app.rag.generation.ollama_llm import LlmBadReply, LlmTimeout, LlmUnavailable
from app.rag.generation.schema import answer_schema
from tests.a6_helpers import SECRET_CLAIM, SECRET_QUESTION, SECRET_QUOTE, FakeDb, ask, build
from tests.rag_answer_helpers import claim, settings

MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": SECRET_QUESTION}]
REPLY = {"status": "answered", "refusal_reason": "none", "claims": [], "conflicting_source_ids": [], "confidence": "medium"}


def result(structured=REPLY, **changes):
    base = dict(is_error=False, structured_output=structured, result="", stop_reason="end_turn", subtype="success", api_error_status=None,
                usage={"input_tokens": 2, "cache_read_input_tokens": 150, "cache_creation_input_tokens": 48, "output_tokens": 30})
    base.update(changes)
    return SimpleNamespace(**base)


def fake(*messages, raises=None, seen=None):
    async def run(prompt, options):
        if seen is not None:
            seen.append((prompt, options))
        if raises is not None:
            raise raises
        return list(messages)
    return run


def llm(run, **changes):
    return ClaudeCodeLlm(settings(llm_provider="claude", **changes), run_query=run)


def test_the_options_follow_the_team_pulse_flow_with_no_tools_and_no_api_key(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-test-not-real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")
    seen = []
    llm(fake(result(), seen=seen)).chat(MESSAGES, answer_schema(["S1"], settings()))
    prompt, options = seen[0]
    assert prompt == SECRET_QUESTION and options.system_prompt == "rules" and options.model == "claude-opus-5-5"
    assert options.tools == [] and options.allowed_tools == [] and options.setting_sources == [] and options.permission_mode == "dontAsk"
    assert options.max_turns == MAX_TURNS and options.effort == "medium" and "rag-claude-empty" in str(options.cwd)
    assert options.env["ANTHROPIC_API_KEY"] == "" and options.env["ANTHROPIC_AUTH_TOKEN"] == ""
    assert options.env["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat-test-not-real"
    schema = json.dumps(options.output_format)
    assert options.output_format["type"] == "json_schema" and "maxLength" not in schema and '"enum": ["S1"]' in schema


def test_the_structured_output_becomes_the_reply():
    reply = llm(fake(SimpleNamespace(content=[]), result())).chat(MESSAGES, {})
    assert json.loads(reply.text) == REPLY and reply.prompt_tokens == 200 and reply.output_tokens == 30 and reply.model == "claude-opus-5-5"
    text_only = llm(fake(result(structured=None, result=json.dumps(REPLY)))).chat(MESSAGES, {})
    assert json.loads(text_only.text) == REPLY


@pytest.mark.parametrize("messages, expected, code", [
    ([result(is_error=True, api_error_status=401)], LlmUnavailable, "claude_credentials"),
    ([result(is_error=True, api_error_status=429)], LlmUnavailable, "claude_rate_limited"),
    ([result(is_error=True, api_error_status=529)], LlmUnavailable, "claude_error_529"),
    ([result(stop_reason="refusal")], LlmBadReply, "refused"),
    ([result(stop_reason="max_tokens")], LlmBadReply, "truncated"),
    ([result(structured=None, result="sorry, no JSON")], LlmBadReply, "not_json"),
    ([SimpleNamespace(content=[])], LlmBadReply, "no_result"),
])
def test_errors_and_bad_replies_map_to_the_existing_codes(messages, expected, code):
    with pytest.raises(expected, match=code):
        llm(fake(*messages)).chat(MESSAGES, {})


def test_a_timeout_or_a_failed_cli_is_unavailable_never_an_answer():
    with pytest.raises(LlmTimeout):
        llm(fake(raises=asyncio.TimeoutError())).chat(MESSAGES, {})
    with pytest.raises(LlmUnavailable, match="claude_code_FileNotFoundError"):
        llm(fake(raises=FileNotFoundError("cli missing"))).chat(MESSAGES, {})


def test_it_also_works_when_called_from_inside_an_event_loop():
    async def inside():
        return llm(fake(result())).chat(MESSAGES, {})
    assert json.loads(asyncio.run(inside()).text) == REPLY


def test_a_subscription_answer_still_passes_every_a3_check():
    config = settings(llm_provider="claude", ops={"metrics_enabled": True})
    good = {**REPLY, "claims": [json.loads(json.dumps(claim(SECRET_CLAIM, ["S1"], SECRET_QUOTE)))]}
    answer = ask(build(FakeDb(), llm=ClaudeCodeLlm(config, run_query=fake(result(structured=good))), config=config))
    assert answer.status == "answered" and answer.citations and answer.model.model == "claude-opus-5-5"
    made_up = {**REPLY, "claims": [claim(SECRET_CLAIM, ["S1"], "a quote that is in no source at all")]}
    refused = ask(build(FakeDb(), llm=ClaudeCodeLlm(config, run_query=fake(result(structured=made_up))), config=config))
    assert refused.answer is None and refused.citations == []
