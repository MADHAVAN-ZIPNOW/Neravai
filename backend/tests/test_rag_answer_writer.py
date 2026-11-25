"""Claude writes the document answer in its own format from the checked facts only (FAKE Claude, invented text)."""
from types import SimpleNamespace

from app.rag.models import RagAnswer
from app.rag.response_models import Citation
from app.rag.verification.answer_writer import rewrite, without_markers

CHECKED = RagAnswer(answer="The notice was sent on 12.03.2023 by registered post. [1]\nThe respondent denies receiving it. [2]",
                    status="answered", confidence="medium", trace_id="t1",
                    citations=[Citation(marker=1, chunk_id=11, document_id=1, page_start=2, page_end=2, section="FACTS",
                                        quotes=["The notice was sent on 12.03.2023 by registered post."]),
                               Citation(marker=2, chunk_id=12, document_id=4, page_start=1, page_end=1, quotes=["denies receiving"])])


def fake(text, seen=None, error=False):
    async def run(prompt, options):
        if seen is not None:
            seen.append((prompt, options))
        return [SimpleNamespace(is_error=error, api_error_status=429 if error else None, structured_output=None, result=text,
                                stop_reason="end_turn", subtype="success")]
    return run


def test_claude_writes_the_text_and_everything_else_is_unchanged():
    seen = []
    out = rewrite("When was the notice sent?", CHECKED, "claude-opus-5-5", "medium", run_query=fake("**12 March 2023**, by registered post.", seen))
    assert out.answer == "**12 March 2023**, by registered post."
    assert out.citations == CHECKED.citations and out.confidence == "medium" and out.status == "answered"
    prompt, options = seen[0]
    assert "The notice was sent on 12.03.2023" in prompt and '"denies receiving"' in prompt and options.tools == []


def test_on_any_failure_the_checked_text_stays_without_markers(monkeypatch):
    out = rewrite("q", CHECKED, "claude-opus-5-5", "medium", run_query=fake("", error=True))
    assert out.answer == "The notice was sent on 12.03.2023 by registered post.\nThe respondent denies receiving it."
    monkeypatch.setenv("RAG_CLAUDE_WRITES_ANSWER", "false")
    assert rewrite("q", CHECKED, "m", "low", run_query=fake("never used")).answer == without_markers(CHECKED.answer)


def test_refusals_are_never_rewritten():
    refused = RagAnswer(status="insufficient", trace_id="t2")
    assert rewrite("q", refused, "m", "low", run_query=fake("invented")) is refused


def test_claude_keeps_real_source_numbers_so_the_screen_can_mark_graph_statements_and_made_up_numbers_are_dropped():
    seen = []
    written = "The notice was sent on 12 March 2023 by registered post. [1]\n- The respondent denies receiving it. [2] [9]\n- A made-up point. [7]"
    out = rewrite("When was the notice sent?", CHECKED, "m", "low", run_query=fake(written, seen))
    assert out.answer == "The notice was sent on 12 March 2023 by registered post. [1]\n- The respondent denies receiving it. [2]\n- A made-up point."
    prompt, options = seen[0]
    assert "[n]" in options.system_prompt and "End every sentence or bullet" in options.system_prompt
