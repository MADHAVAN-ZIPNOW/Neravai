"""General conversation with Claude (greetings, follow-ups, legal knowledge, optional web search), with a FAKE Claude: nothing is sent."""
from types import SimpleNamespace

import pytest

from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmUnavailable
from app.services.general_chat import reply, transcript


def result(text="Hello! How can I help?", **changes):
    base = dict(is_error=False, structured_output=None, result=text, stop_reason="end_turn", subtype="success", api_error_status=None, usage={})
    base.update(changes)
    return SimpleNamespace(**base)


def fake(*messages, seen=None):
    async def run(prompt, options):
        if seen is not None:
            seen.append((prompt, options))
        return list(messages)
    return run


def test_claude_sees_the_recent_conversation_and_the_petition_in_progress():
    history = [{"role": "user", "content": "I need a divorce petition"}, {"role": "assistant", "content": "Please give: 1. names 2. dates"}]
    prompt = transcript(history, "hii", "divorce, Family Court Chennai")
    assert prompt.startswith("[Petition in progress: divorce, Family Court Chennai]")
    assert "User: I need a divorce petition" in prompt and "Assistant: Please give" in prompt and prompt.endswith("User: hii\n\nAssistant:")
    long = [{"role": "user", "content": f"m{i}"} for i in range(30)]
    kept = transcript(long, "x", None)
    assert "User: m18" in kept and "User: m17" not in kept  # only the last 12 turns


def test_web_search_is_on_by_default_and_only_web_tools_are_ever_enabled(monkeypatch):
    monkeypatch.delenv("CHAT_WEB_SEARCH", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")
    seen = []
    assert reply("What changed in the BNSS?", [], run_query=fake(result("Sources: ..."), seen=seen)) == "Sources: ..."
    _, options = seen[0]
    assert options.allowed_tools == ["WebSearch", "WebFetch"] and options.tools == ["WebSearch", "WebFetch"]
    assert "Keep client and party names out" in options.system_prompt and options.env["ANTHROPIC_API_KEY"] == ""
    monkeypatch.setenv("CHAT_WEB_SEARCH", "false")
    seen.clear()
    reply("hi", [], run_query=fake(result(), seen=seen))
    assert seen[0][1].tools == [] and "search and read the web" not in seen[0][1].system_prompt


def test_no_caller_can_switch_on_files_or_a_shell():
    from app.core.claude_subscription import subscription_options
    options = subscription_options("claude-opus-5-5", "s", "low", tools=("Bash", "Read", "Write", "WebSearch"))
    assert options.allowed_tools == ["WebSearch"]


def test_failures_are_clear_errors_not_answers():
    with pytest.raises(PetitionLlmUnavailable):
        reply("hi", [], run_query=fake(result(is_error=True, api_error_status=401)))
    with pytest.raises(PetitionLlmBadResponse):
        reply("hi", [], run_query=fake(result("  ")))


def tool_message(name):
    return SimpleNamespace(content=[SimpleNamespace(name=name, input={"query": "x"})])


def test_the_source_is_web_only_when_claude_really_used_the_web(monkeypatch):
    from app.services.general_chat import reply_with_source
    monkeypatch.delenv("CHAT_WEB_SEARCH", raising=False)
    assert reply_with_source("hi", [], run_query=fake(result("Hello")))[1] == "model"  # allowed to search, did not
    assert reply_with_source("BNSS update?", [], run_query=fake(tool_message("WebSearch"), result("Sources: ...")))[1] == "web"
    assert reply_with_source("BNSS update?", [], run_query=fake(tool_message("WebFetch"), result("Sources: ...")))[1] == "web"
    assert reply_with_source("hi", [], run_query=fake(tool_message("Read"), result("Hello")))[1] == "model"  # not a web tool
    monkeypatch.setenv("CHAT_WEB_SEARCH", "false")
    assert reply_with_source("hi", [], run_query=fake(tool_message("WebSearch"), result("Hello")))[1] == "model"


def test_the_reply_endpoint_says_where_the_answer_came_from(monkeypatch):
    from app.api import chat_intent
    from app.api.auth import current_user
    from app.api.main import app
    from tests.asgi_client import Client
    app.dependency_overrides[current_user] = lambda: {"name": "tester", "username": "tester", "role": "admin"}
    try:
        client = Client(app)
        monkeypatch.setattr(chat_intent, "reply_with_source", lambda *a, **k: ("From the web", "web"))
        response = client.post("/api/chat/reply", json={"message": "latest BNSS change?"})
        assert response.status_code == 200 and response.json() == {"reply": "From the web", "source": "web"}
        monkeypatch.setattr(chat_intent, "reply_with_source", lambda *a, **k: ("Hello", "model"))
        assert client.post("/api/chat/reply", json={"message": "hi"}).json()["source"] == "model"
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_fast_mode_asks_for_a_short_spoken_answer_with_low_effort_and_fewer_web_steps(monkeypatch):
    from app.services.general_chat import reply_with_source
    monkeypatch.delenv("CHAT_WEB_SEARCH", raising=False)
    seen = []
    reply_with_source("What changed in the BNSS?", [], run_query=fake(result("ok"), seen=seen), fast=True)
    _, options = seen[0]
    assert "read aloud" in options.system_prompt and options.max_turns == 6 and options.effort == "low"
    seen.clear()
    reply_with_source("What changed in the BNSS?", [], run_query=fake(result("ok"), seen=seen))
    assert "read aloud" not in seen[0][1].system_prompt and seen[0][1].max_turns == 20
