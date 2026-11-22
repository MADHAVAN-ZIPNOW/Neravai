"""Claude words the chat replies and drafts the grounds (FAKE Claude: nothing is sent). Invented facts only."""
from types import SimpleNamespace

import pytest

from app.petition.db.template_definition_repository import SectionDef
from app.petition.services import ai_section_writer, claude_replies
from app.petition.services.template_renderer import render
from tests.petition.assistant_helpers import FakeCaseRepo, complete_case_data, definition
from tests.petition.test_template_driven_chat import FakeFieldModel, say, start


def claude(text=None, structured=None, seen=None):
    async def run(prompt, options):
        if seen is not None:
            seen.append((prompt, options))
        return [SimpleNamespace(is_error=False, api_error_status=None, structured_output=structured, result=text or "",
                                stop_reason="end_turn", subtype="success")]
    return run


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(claude_replies, "CaseRepository", FakeCaseRepo)


def test_claude_words_the_reply_from_what_the_app_knows(monkeypatch):
    seen = []
    monkeypatch.setattr(claude_replies, "RUN_QUERY", claude("Thanks. I still need the FIR number.", seen=seen))
    session, chat = start(monkeypatch)
    reply = say(session, chat, FakeFieldModel({}), "Bail petition for Tamil Nadu in English.")
    assert reply.assistant_message.content == "Thanks. I still need the FIR number."
    prompt = seen[-1][0]
    assert "rule-built reply" in prompt and "Bail petition for Tamil Nadu in English." in prompt
    assert session.messages[-1].content == "Thanks. I still need the FIR number."  # what is stored is what is shown


def test_without_claude_the_rule_built_reply_stays(monkeypatch):
    monkeypatch.setattr(claude_replies, "RUN_QUERY", claude(""))
    session, chat = start(monkeypatch)
    reply = say(session, chat, FakeFieldModel({}), "Bail petition for Tamil Nadu in English.")
    assert reply.assistant_message.content.strip() != ""


GROUNDS = SectionDef("grounds_section", "Grounds", 99, "ai_generated_section", "{{grounds_section}}", None, None)


def grounds_definition():
    base = definition("approved")
    return base.__class__(**{**base.__dict__, "sections": base.sections + [GROUNDS], "ai_section_ids": frozenset({"grounds_section"})})


def test_claude_drafts_the_grounds_and_the_renderer_numbers_them():
    values = {"grounds_facts_input": "The husband beat her daily from 2019.", "petitioner_name": "Meena"}
    paragraphs = ["The respondent subjected the petitioner to cruelty since 2019.", "Such conduct is cruelty under the Act."]
    drafts = ai_section_writer.draft_sections(grounds_definition(), values, run_query=claude(structured={"paragraphs": paragraphs}))
    assert drafts == {"grounds_section": paragraphs}
    result = render(grounds_definition(), complete_case_data(), drafts=drafts)
    texts = [b.text for b in result.blocks if hasattr(b, "text")]
    assert any(t.endswith("The respondent subjected the petitioner to cruelty since 2019.") and t[0].isdigit() for t in texts)


def test_a_draft_with_an_invented_date_or_number_is_dropped():
    values = {"grounds_facts_input": "The husband beat her daily."}
    invented = {"paragraphs": ["On 14.02.2021 the respondent assaulted the petitioner."]}
    assert ai_section_writer.draft_sections(grounds_definition(), values, run_query=claude(structured=invented)) == {}


def test_nothing_is_drafted_without_the_lawyers_notes_or_when_the_lawyer_wrote_the_section():
    run = claude(structured={"paragraphs": ["x"]})
    assert ai_section_writer.draft_sections(grounds_definition(), {}, run_query=run) == {}
    assert ai_section_writer.draft_sections(grounds_definition(), {"grounds_facts_input": "a", "grounds_section": "own text"},
                                            run_query=run) == {}
