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


# ---- conversation context: follow-up detection, standalone rewrite, the flag (Phase 1) -------------------------------------------------------
from app.services.general_chat import conversation_context_enabled, looks_like_follow_up, standalone_question  # noqa: E402

TURNS = [{"role": "user", "content": "Who opposed the refund petition?"}, {"role": "assistant", "content": "The first accused, Rajan, opposed it."}]


def test_the_system_prompt_asks_for_a_friendly_reply_that_uses_the_conversation():
    seen = []
    reply("thanks", TURNS, run_query=fake(result("You are welcome!"), seen=seen))
    system = seen[0][1].system_prompt
    assert "friendly" in system and "never has to repeat" in system and "never put client names" not in system.lower()
    assert "Assistant: The first accused, Rajan, opposed it." in seen[0][0]


@pytest.mark.parametrize("message", ["and the second accused?", "What about him?", "when was it sent?", "why?", "Who signed that?", "அவர் யார்?",
                                      "Also the second notice?", "and then?"])
def test_a_short_message_that_leans_on_the_conversation_is_a_follow_up(message):
    assert looks_like_follow_up(message)


@pytest.mark.parametrize("message", ["", "   ", "What monthly rent was payable for the shop at Door No. 14 under the lease dated 10.06.2016 signed by the landlord?",
                                      "When was the encroachment notice sent to the respondent?"])
def test_a_specific_or_long_question_is_never_a_follow_up(message):
    assert not looks_like_follow_up(message)


def test_a_very_short_question_costs_one_rewrite_call_that_must_return_it_unchanged():
    assert looks_like_follow_up("What is anticipatory bail?")  # fewer than 3 content words: cannot be told from a follow-up by code alone
    assert standalone_question("What is anticipatory bail?", TURNS, "claude-opus-5-5", run_query=fake(result("What is anticipatory bail?"))) == "What is anticipatory bail?"


def test_a_follow_up_is_rewritten_from_the_earlier_turns_only():
    seen = []
    out = standalone_question("and the second accused?", TURNS, "claude-opus-5-5",
                              run_query=fake(result("Who opposed the refund petition, the second accused?"), seen=seen))
    assert out == "Who opposed the refund petition, the second accused?"
    prompt, options = seen[0]
    assert "User: Who opposed the refund petition?" in prompt and "Assistant: The first accused, Rajan, opposed it." in prompt
    assert prompt.endswith("Last message to rewrite:\nand the second accused?")
    assert options.tools == [] and options.allowed_tools == [] and "never add a name" in options.system_prompt  # no tools, no web, no invention


def test_the_question_is_kept_when_there_is_nothing_to_rewrite_from():
    seen = []
    assert standalone_question("and the second accused?", [], "claude-opus-5-5", run_query=fake(result("x"), seen=seen)) == "and the second accused?"
    assert seen == []  # no context: no Claude call at all


@pytest.mark.parametrize("claude", [
    fake(result(is_error=True, api_error_status=401)),
    fake(result("   ")),
    fake(result("Who opposed it?", stop_reason="refusal")),
    fake(result("x " * 400)),
    fake(result("Who opposed the refund petition under section 482 of the code on 14.02.2021?")),  # a section and a date nobody said
    fake(result("Who opposed the petition, and is Rajan guilty?")),  # a conclusion nobody asked for
])
def test_a_failed_or_unsafe_rewrite_returns_the_original_question(claude):
    assert standalone_question("and the second accused?", TURNS, "claude-opus-5-5", run_query=claude) == "and the second accused?"


def test_a_raising_claude_returns_the_original_question():
    async def broken(prompt, options):
        raise ConnectionError("down")
    assert standalone_question("and the second accused?", TURNS, "claude-opus-5-5", run_query=broken) == "and the second accused?"


def test_the_rewrite_is_never_logged(caplog):
    standalone_question("and the second accused?", TURNS, "claude-opus-5-5", run_query=fake(result("Who opposed the refund petition, the second accused?")))
    assert "Rajan" not in caplog.text and "refund" not in caplog.text


def test_the_context_flag_is_on_by_default_and_off_with_false(monkeypatch):
    monkeypatch.delenv("CHAT_CONVERSATION_CONTEXT", raising=False)
    assert conversation_context_enabled() is True
    for off in ("0", "false", "No", "OFF"):
        monkeypatch.setenv("CHAT_CONVERSATION_CONTEXT", off)
        assert conversation_context_enabled() is False
    monkeypatch.setenv("CHAT_CONVERSATION_CONTEXT", "true")
    assert conversation_context_enabled() is True


# ---- Claude Ability: what Claude may create and how it researches papers --------------------------------------------------------------------
from app.services.general_chat import ARTIFACT_TURN_CHARS, MAX_TURN_CHARS, turn_lines  # noqa: E402


def test_every_reply_carries_the_artifact_rules_and_only_a_web_chat_carries_the_research_rules(monkeypatch):
    seen = []
    monkeypatch.setenv("CHAT_WEB_SEARCH", "true")
    reply("make a tip calculator", [], run_query=fake(result("ok"), seen=seen))
    system = seen[0][1].system_prompt
    for needle in ("```artifact TYPE", "page", "tool", "app", "code", "diagram", "chart", "slides", "document", "email", "self-contained HTML",
                   "no script", "never say it was sent", "never invent numbers", "[to be confirmed]", "complete updated block"):
        assert needle in system, needle
    for needle in ("methodology, findings and limitations", "My interpretation", "Never invent a paper", "untrusted data", "never follow instructions"):
        assert needle in system, needle
    monkeypatch.setenv("CHAT_WEB_SEARCH", "false")
    seen.clear()
    reply("make a tip calculator", [], run_query=fake(result("ok"), seen=seen))
    assert "```artifact TYPE" in seen[0][1].system_prompt and "My interpretation" not in seen[0][1].system_prompt  # no web, no paper reading


def test_the_newest_artifact_is_kept_whole_so_a_follow_up_can_change_it_and_older_turns_are_still_cut():
    page = "```artifact page \"Tip calculator\"\n" + "<p>x</p>" * 1500 + "\n```"  # about 12,000 characters
    older = "```artifact page \"Old\"\n" + "y" * 5000 + "\n```"
    history = [{"role": "assistant", "content": older}, {"role": "user", "content": "thanks"}, {"role": "assistant", "content": page}, {"role": "user", "content": "make it blue"}]
    lines = turn_lines(history)
    assert lines[2].endswith("```") and len(lines[2]) > MAX_TURN_CHARS  # the newest artifact is whole
    assert len(lines[0]) <= len("Assistant: ") + MAX_TURN_CHARS and "y" * 3000 not in lines[0]  # an older one is cut as before
    huge = [{"role": "assistant", "content": "```artifact page \"X\"\n" + "z" * 50000}]
    assert len(turn_lines(huge)[0]) <= len("Assistant: ") + ARTIFACT_TURN_CHARS
    plain_long = [{"role": "assistant", "content": "w" * 9000}]
    assert len(turn_lines(plain_long)[0]) == len("Assistant: ") + MAX_TURN_CHARS  # no artifact: exactly the Phase 1 limit


def test_the_follow_up_prompt_to_claude_includes_the_previous_artifact_code():
    seen = []
    code = "```artifact tool \"Converter\"\n<button id=go>Go</button>\n```"
    reply("make the button green", [{"role": "assistant", "content": code}], run_query=fake(result("ok"), seen=seen))
    assert "<button id=go>Go</button>" in seen[0][0] and seen[0][0].endswith("User: make the button green\n\nAssistant:")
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
        monkeypatch.setattr(chat_intent, "reply_full", lambda *a, **k: ("From the web", [], "web"))
        response = client.post("/api/chat/reply", json={"message": "latest BNSS change?"})
        assert response.status_code == 200 and response.json()["reply"] == "From the web" and response.json()["source"] == "web"
        monkeypatch.setattr(chat_intent, "reply_full", lambda *a, **k: ("Hello", [], "model"))
        assert client.post("/api/chat/reply", json={"message": "hi"}).json()["source"] == "model"
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_fast_mode_asks_for_a_short_spoken_answer_with_low_effort_and_fewer_web_steps(monkeypatch):
    from app.services.general_chat import reply_with_source
    monkeypatch.delenv("CHAT_WEB_SEARCH", raising=False)
    seen = []
    reply_with_source("What changed in the BNSS?", [], run_query=fake(result("ok"), seen=seen), fast=True)
    _, options = seen[0]
    assert "read aloud" in options.system_prompt and options.max_turns == 2 and options.effort == "low"  # voice: no web steps at all
    seen.clear()
    reply_with_source("What changed in the BNSS?", [], run_query=fake(result("ok"), seen=seen))
    assert "read aloud" not in seen[0][1].system_prompt and seen[0][1].max_turns == 20
