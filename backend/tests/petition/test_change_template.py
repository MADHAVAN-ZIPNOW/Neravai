"""A lawyer who already has a petition can ask for another version or variant of the same petition: the chat lists the
other templates, a number picks one, and the facts already given are kept. The model is not called for either step."""
import pytest

from app.petition.services import case_service, chat_service
from app.petition.services.template_question import wants_other_template
from tests.petition.assistant_helpers import FakePetitionLlm, FakeSession, definition, facts, rec, wire
from tests.petition.fakes import uid

CRUELTY = dict(petition_type="contested divorce petition for cruelty", jurisdiction="Tamil Nadu", language="tamil",
               grounds=["cruelty"], petitioner={"full_name": "Meena", "age": 40}, respondent={"full_name": "Ravi"})


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")


def start(monkeypatch, *records):
    defs = {r.template_id: definition(r.status, template_id=r.template_id) for r in records}
    session = wire(monkeypatch, FakeSession(records, defs))
    return session, chat_service.create_chat(session, "alice", None)


def say(session, chat, llm, text):
    return chat_service.send_message(session, llm, "alice", chat.id, text)


def test_which_messages_count_as_asking_for_another_template():
    for yes in ("another version", "Give me a different format", "change template", "can I see other variant", "வேறு வடிவம்",
                "மற்றொரு பதிப்பு வேண்டும்"):
        assert wants_other_template(yes), yes
    for no in ("Petitioner Meena, age 40", "The format of the invitation was different from the usual one and she was upset about it",
               "2", "ok"):
        assert not wants_other_template(no), no


def test_another_version_lists_the_other_templates_and_a_number_switches_with_the_facts_kept(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", "1.0", "approved"), rec(2, "tn_a", "1.1", "approved"),
                          rec(3, "tn_b", "1.0", "approved"))
    model = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, model, "Meena v Ravi cruelty Tamil Nadu Tamil")
    case = session.cases[chat.case_id]
    case_service.select_template(session, "alice", chat.case_id, uid(2))  # the lawyer chose tn_a v1.1
    calls_before = len(model.calls)

    reply = say(session, chat, model, "another version")
    text = reply.assistant_message.content
    assert "Which template do you want for the same facts?" in text and "your details are kept" in text
    assert "tn b (v1.0" in text and "tn a" not in text  # one line per variant; the one in use is not offered again
    assert len(model.calls) == calls_before  # asking for another version never calls the model

    switched = say(session, chat, model, "1")
    case = session.cases[chat.case_id]
    assert case.template_id == uid(3) and case.template_version == "1.0" and "pending_question" not in case.case_data
    assert case.case_data["facts"]["petitioner"]["full_name"] == "Meena"  # the facts stayed
    assert any(f.key == "petitioner_name" and f.value == "Meena" for f in switched.case.fields)
    assert len(model.calls) == calls_before


def test_with_no_other_template_the_chat_says_so(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", "1.0", "approved"))
    model = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, model, "Meena v Ravi cruelty Tamil Nadu Tamil")
    reply = say(session, chat, model, "different format")
    assert "no other template" in reply.assistant_message.content
    assert session.cases[chat.case_id].template_id == uid(1)
    tamil = say(session, chat, model, "வேறு வடிவம்")
    assert "வேறு வார்ப்புரு இன்னும் இல்லை" in tamil.assistant_message.content


def test_a_number_that_is_not_an_option_changes_nothing(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", "1.0", "approved"), rec(2, "tn_b", "1.0", "approved"))
    model = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, model, "Meena v Ravi cruelty Tamil Nadu Tamil")
    case_service.select_template(session, "alice", chat.case_id, uid(1))
    say(session, chat, model, "change template")
    say(session, chat, model, "9")
    assert session.cases[chat.case_id].template_id == uid(1)


def test_many_variants_and_versions_give_one_line_per_variant(monkeypatch):
    records = [rec(i, f"tn_v{v}", f"1.{n}", "approved") for i, (v, n) in enumerate([(1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (3, 0), (4, 0), (4, 1)], 1)]
    session, chat = start(monkeypatch, *records)
    model = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, model, "Meena v Ravi cruelty Tamil Nadu Tamil")
    reply = say(session, chat, model, "another version")
    lines = [ln for ln in reply.assistant_message.content.splitlines() if ln[:2].strip().rstrip(".").isdigit()]
    assert len(lines) == 3 and not any("v1.0" in ln and "tn v1" in ln for ln in lines)  # 4 variants, minus the one in use
