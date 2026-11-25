"""Claude for the petition chat and the Template Builder (PETITION_LLM_PROVIDER=claude), with a FAKE Claude: nothing is sent.
All text is invented."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.petition.services import build_service
from app.petition.services.claude_petition_client import (JSON_RULE, ClaudePetitionClient, first_json_object, petition_llm,
                                                          petition_provider)
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmClient, PetitionLlmError, PetitionLlmUnavailable

FACTS = {"petition_type": "divorce", "jurisdiction": "Tamil Nadu", "language": "english", "petitioner": {"full_name": "Zephyrine Quillfeather"},
         "reliefs_sought": ["dissolution of marriage"]}


def result(text="", **changes):
    base = dict(is_error=False, structured_output=None, result=text, stop_reason="end_turn", subtype="success", api_error_status=None, usage={})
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


def test_claude_is_the_only_petition_model(monkeypatch):
    monkeypatch.delenv("PETITION_LLM_PROVIDER", raising=False)
    assert petition_provider() == "claude" and isinstance(petition_llm(), ClaudePetitionClient)  # Claude is the default
    monkeypatch.setenv("PETITION_LLM_PROVIDER", "ollama")  # no other provider exists: the setting cannot switch the model
    assert petition_provider() == "claude" and isinstance(petition_llm(), ClaudePetitionClient)
    assert build_service.run_build.__defaults__[0] is petition_llm  # the Template Builder uses the same client


def test_case_facts_are_extracted_by_claude_with_the_subscription_login_and_no_tools(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-test-not-real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")
    seen = []
    client = ClaudePetitionClient(run_query=fake(result("```json\n" + json.dumps(FACTS) + "\n```"), seen=seen))
    facts = client.extract_case_facts("Zephyrine Quillfeather seeks a divorce in Tamil Nadu.", {})
    assert facts.petition_type == "divorce" and facts.petitioner.full_name == "Zephyrine Quillfeather"
    prompt, options = seen[0]
    assert "Zephyrine Quillfeather seeks a divorce" in prompt and JSON_RULE in options.system_prompt
    assert options.tools == [] and options.allowed_tools == [] and options.setting_sources == [] and options.model == "claude-opus-5-5"
    assert options.env["ANTHROPIC_API_KEY"] == "" and options.env["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat-test-not-real"


def test_a_bad_first_reply_is_retried_with_the_correction_in_the_prompt():
    seen = []
    replies = iter([result("not json at all"), result(json.dumps(FACTS))])

    async def run(prompt, options):
        seen.append(prompt)
        return [next(replies)]
    facts = ClaudePetitionClient(run_query=run).extract_case_facts("facts", {})
    assert facts.petition_type == "divorce" and "[assistant]" in seen[1] and "invalid" in seen[1]


def test_status_reports_ready_only_with_a_token(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    assert ClaudePetitionClient().status()["model_ready"] is False
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    assert ClaudePetitionClient().status() == {"reachable": True, "model": "claude-opus-5-5", "model_ready": True, "message": "ready"}


@pytest.mark.parametrize("messages, raises, expected", [
    ([result(is_error=True, api_error_status=401)], None, PetitionLlmUnavailable),
    ([result(is_error=True, api_error_status=429)], None, PetitionLlmError),
    ([result(stop_reason="refusal")], None, PetitionLlmBadResponse),
    ([result("   ")], None, PetitionLlmBadResponse),
    ([], asyncio.TimeoutError(), PetitionLlmError),
])
def test_failures_become_the_errors_the_chat_already_handles(messages, raises, expected):
    with pytest.raises(expected):
        ClaudePetitionClient(run_query=fake(*messages, raises=raises))._chat([{"role": "user", "content": "x"}], json_mode=True)


def test_the_json_object_is_cut_out_of_a_wrapped_reply():
    assert first_json_object('Here it is:\n```json\n{"a": 1}\n```') == '{"a": 1}'
    assert first_json_object('{"a": {"b": 2}} done') == '{"a": {"b": 2}}'


def test_the_model_picked_under_the_chat_box_is_used_for_that_request(monkeypatch):
    from app.petition.services.claude_petition_client import current_model, use_model

    monkeypatch.delenv("PETITION_CLAUDE_MODEL", raising=False)
    use_model("haiku")
    try:
        assert current_model() == "claude-haiku-5-5" and ClaudePetitionClient().model == "claude-haiku-5-5"
        client = ClaudePetitionClient()
        use_model("opus", client)
        assert client.model == "claude-opus-5-5"
        use_model("not-a-model")  # unknown picks fall back to the server default
        assert current_model() == "claude-opus-5-5"
    finally:
        use_model(None)
