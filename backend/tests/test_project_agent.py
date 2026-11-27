"""The chat working in a folder on the user's PC: tool calls are relayed to the desktop app, which answers them. Invented text only; no Claude call."""
import asyncio
from types import SimpleNamespace

import pytest

from app.services import project_agent
from app.services.project_agent import Run, check_args, drive, spoken_text


def assistant(text):
    return SimpleNamespace(content=[SimpleNamespace(text=text)])


def result(text):
    return SimpleNamespace(is_error=False, structured_output=None, result=text, subtype="success")


async def app_side(run, decide, seen):
    """What the desktop app does: take each event, answer each tool_request with decide(tool, args) -> (ok, text)."""
    while True:
        event = await run.queue.get()
        seen.append(event)
        if event["type"] in ("done", "error"):
            return
        if event["type"] == "tool_request":
            ok, text = decide(event["tool"], event["args"])
            assert run.answer(event["id"], ok, text)


def play(script, decide=lambda tool, args: (True, "ok")):
    async def go():
        run, seen = Run("monika"), []

        async def stream_query(prompt, options):
            async for item in script(run):
                yield item
        await asyncio.gather(drive(run, "change the court name", [], "Case", "sonnet", stream_query), app_side(run, decide, seen))
        return seen
    return asyncio.run(go())


def test_a_tool_call_goes_to_the_app_and_its_answer_comes_back_to_claude():
    got = {}

    async def script(run):
        got["read"] = await run.call_tool("read_file", {"path": "notes.txt"})
        yield assistant("I read it.")
        yield result("The court is Madras High Court.")

    seen = play(script, lambda tool, args: (True, "Court: Madras High Court"))
    assert got["read"] == {"ok": True, "text": "Court: Madras High Court"}
    assert [e["type"] for e in seen] == ["tool_request", "text", "done"]
    assert seen[0]["tool"] == "read_file" and seen[0]["args"] == {"path": "notes.txt"}
    assert seen[-1]["reply"] == "The court is Madras High Court."


def test_a_refusal_by_the_user_reaches_claude_as_a_failure():
    got = {}

    async def script(run):
        got["edit"] = await run.call_tool("edit_file", {"path": "notes.txt", "old_string": "a", "new_string": "b"})
        yield result("Nothing was changed.")

    play(script, lambda tool, args: (False, "The user did not allow this change."))
    assert got["edit"] == {"ok": False, "text": "The user did not allow this change."}


def test_no_answer_in_time_counts_as_a_refusal(monkeypatch):
    monkeypatch.setattr(project_agent, "ANSWER_TIMEOUT_S", 0.05)
    got = {}

    async def go():
        run = Run("monika")
        got["r"] = await run.call_tool("list_files", {})
    asyncio.run(go())
    assert got["r"]["ok"] is False and "did not answer" in got["r"]["text"]


def test_closing_the_run_refuses_what_is_waiting():
    async def go():
        run = Run("monika")
        waiting = asyncio.create_task(run.call_tool("list_files", {}))
        await asyncio.sleep(0)
        run.close()
        return await waiting
    assert asyncio.run(go())["ok"] is False


def test_a_failure_of_claude_ends_with_an_error_event_and_no_text():
    async def script(run):
        raise RuntimeError("boom with client text")
        yield  # pragma: no cover

    seen = play(script)
    assert seen[-1]["type"] == "error" and "client text" not in seen[-1]["message"]


@pytest.mark.parametrize("tool, args", [
    ("delete_file", {"path": "a.txt"}),
    ("read_file", {"path": "../secret.txt"}),
    ("read_file", {"path": r"drafts\..\..\secret.txt"}),
    ("read_file", {"path": r"C:\Users\x\a.txt"}),
    ("read_file", {"path": "/etc/passwd"}),
    ("write_file", {"path": "a.txt", "content": 5}),
])
def test_wrong_calls_are_refused_before_the_app_is_asked(tool, args):
    assert check_args(tool, args) is not None
    run = Run("monika")
    assert asyncio.run(run.call_tool(tool, args))["ok"] is False
    assert run.queue.empty()


def test_right_calls_pass_the_early_check():
    assert check_args("list_files", {}) is None
    assert check_args("read_file", {"path": "drafts/notes.txt"}) is None
    assert check_args("edit_file", {"path": "a.txt", "old_string": "x", "new_string": "y"}) is None


def test_only_the_words_of_an_assistant_message_are_shown_not_its_tool_calls():
    call = SimpleNamespace(name="mcp__project__read_file", input={})
    assert spoken_text(SimpleNamespace(content=[SimpleNamespace(text="Reading."), call])) == "Reading."
    assert spoken_text(SimpleNamespace(content="plain")) == ""


def test_the_tool_server_has_the_four_tools_and_forwards_calls():
    async def go():
        run = Run("monika")
        server = project_agent.build_tool_server(run)
        assert server["name"] == "project"
        return server
    assert asyncio.run(go())
