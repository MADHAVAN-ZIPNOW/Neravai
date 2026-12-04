from types import SimpleNamespace
import logging

import pytest

from app.petition.services import case_service, chat_service
from app.petition.services.petition_llm_client import PetitionLlmUnavailable
from tests.petition.assistant_helpers import (FakePetitionLlm, FakeSession, complete_case_data, definition, facts, rec,
                                     wire)
from tests.petition.fakes import uid

CRUELTY = dict(petition_type="contested divorce petition for cruelty", jurisdiction="Tamil Nadu", language="tamil",
               grounds=["cruelty"], petitioner={"full_name": "Meena", "age": 40})
READY = "All required details are collected. Generate petition?"


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")


def start(monkeypatch, *records, user="alice"):
    defs = {r.template_id: definition(r.status, template_id=r.template_id) for r in records}
    session = wire(monkeypatch, FakeSession(records, defs))
    return session, chat_service.create_chat(session, user, None)


def say(session, chat, llm, text="Please prepare it.", user="alice"):
    return chat_service.send_message(session, llm, user, chat.id, text)


# 6 template exact match
def test_first_message_selects_the_exact_template(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    reply = say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    case = session.cases[chat.case_id]
    assert (case.template_id, case.template_version, case.petition_type) == (uid(1), "1.2", "divorce_contested_cruelty")
    assert (case.jurisdiction, case.language) == ("Tamil Nadu, India - Sub Court", "tamil")
    assert reply.case.template.template_name == "tn_divorce_contested_13_1_ia_tamil" and "I can help prepare a contested divorce petition" in reply.assistant_message.content


# 7 fallback
def test_a_different_state_falls_back_to_the_same_language(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved", jurisdiction="Kerala, India - Sub Court"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    assert session.cases[chat.case_id].template_id == uid(1)


# 8 multiple matches: the default variant is used without asking; the others are shown only on request
def test_several_variants_use_the_default_without_asking_and_the_others_are_offered_on_request(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", status="approved"), rec(2, "tn_b", status="approved"))
    model = FakePetitionLlm(facts(**CRUELTY))
    reply = say(session, chat, model)
    case = session.cases[chat.case_id]
    assert (case.template_id, case.status) == (uid(1), "collecting") and reply.case.template.template_id == uid(1)
    assert "More than one template fits" not in reply.assistant_message.content and "Which template" not in reply.assistant_message.content
    assert "I used the '" in reply.assistant_message.content and 'Say "another version"' in reply.assistant_message.content
    other = say(session, chat, model, "another version")
    assert "2. " not in other.assistant_message.content and "1. tn b" in other.assistant_message.content
    say(session, chat, model, "1")
    assert session.cases[chat.case_id].template_id == uid(2)


def test_an_approved_variant_is_the_default_over_a_draft(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", status="draft"), rec(2, "tn_b", status="approved"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    assert session.cases[chat.case_id].template_id == uid(2)


# 9 no match
def test_no_matching_template_asks_the_user_to_choose_or_upload(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_bail", status="approved", petition_type="bail"))
    reply = say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    assert reply.case.status == "no_template" and "choose a template from the list, or upload one" in reply.assistant_message.content
    assert [t.template_id for t in reply.case.template_options] == [uid(1)]


def test_a_template_outside_the_allowed_list_cannot_be_chosen(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    with pytest.raises(case_service.TemplateNotUsable):
        case_service.select_template(session, "alice", chat.case_id, 99)


# 10 draft rejected in production
def test_a_draft_template_is_not_selected_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    session, chat = start(monkeypatch, rec(1, status="draft"))
    reply = say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    case = session.cases[chat.case_id]
    assert case.template_id is None and case.status == "no_template"
    assert "not approved for production use" in reply.assistant_message.content and reply.case.template_options == []
    with pytest.raises(case_service.TemplateNotUsable):
        case_service.select_template(session, "alice", chat.case_id, 1)


def test_app_env_defaults_to_production(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    session, chat = start(monkeypatch, rec(1, status="draft"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    assert session.cases[chat.case_id].template_id is None


# 11 draft allowed in development and test only
@pytest.mark.parametrize("env,allowed", [("development", True), ("test", True), ("production", False), ("staging", False)])
def test_drafts_are_allowed_only_in_development_and_test(monkeypatch, env, allowed):
    monkeypatch.setenv("APP_ENV", env)
    session, chat = start(monkeypatch, rec(1, status="draft"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    assert (session.cases[chat.case_id].template_id == uid(1)) is allowed


# asks only for what is missing
def test_the_reply_asks_only_for_missing_details(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    reply = say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    content = reply.assistant_message.content
    assert "Details received so far:\n- Petitioner name: Meena\n- Petitioner age: 40" in content
    assert "Please provide the following details:\n1. Respondent name\n2. Date of marriage" in content
    assert "Court city" not in content  # form-only details are not asked for in the chat
    assert READY not in content and reply.case.can_generate is False


def test_a_complete_case_offers_to_generate(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    case = session.cases[chat.case_id]
    case.case_data, case.template_id, case.template_version, case.petition_type = complete_case_data(), uid(1), "1.2", "x"
    reply = say(session, chat, FakePetitionLlm(facts()))
    assert READY in reply.assistant_message.content and reply.case.can_generate and case.status == "ready"


def test_english_cases_get_english_only_replies(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved", language="English"))
    reply = say(session, chat, FakePetitionLlm(facts(**{**CRUELTY, "language": "english"})))
    assert "நீதிமன்ற" not in reply.assistant_message.content
    assert "Please provide the following details:" in reply.assistant_message.content


def test_missing_petition_details_are_asked_for_before_a_template_is_chosen(monkeypatch):
    bail = rec(2, "tn_bail_english", petition_type="bail", language="English")
    session, chat = start(monkeypatch, rec(1, status="approved"), bail)
    reply = say(session, chat, FakePetitionLlm(facts(petitioner={"full_name": "Meena"})))
    # nothing names the petition, so the chat asks which one, listing the petitions that really exist
    assert "Which petition do you need?" in reply.assistant_message.content and "1. " in reply.assistant_message.content
    assert session.cases[chat.case_id].template_id is None and reply.case.missing == ["petition_type", "jurisdiction", "language"]


# facts handling through the chat
def test_later_messages_never_erase_known_facts(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    llm = FakePetitionLlm(facts(**CRUELTY), facts(petitioner={"full_name": None, "age": None}, jurisdiction=None))
    say(session, chat, llm)
    say(session, chat, llm, "Nothing new.")
    stored = session.cases[chat.case_id].case_data["facts"]
    assert stored["petitioner"] == {"full_name": "Meena", "age": 40} and stored["jurisdiction"] == "Tamil Nadu"


def test_what_the_lawyer_says_now_replaces_an_earlier_manual_edit(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    case_service.edit_case(session, "alice", chat.case_id, {"petitioner_name": "Edited Name"})
    assert session.cases[chat.case_id].case_data["fields"]["petitioner_name"] == "Edited Name"
    say(session, chat, FakePetitionLlm(facts(petitioner={"full_name": "Meena K"})))
    data = session.cases[chat.case_id].case_data
    assert "petitioner_name" not in data["fields"] and data["facts"]["petitioner"]["full_name"] == "Meena K"


# 19 chat history persistence
def test_the_chat_history_is_saved_in_order_and_can_be_cleared(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    llm = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, llm, "First message")
    say(session, chat, llm, "Second message")
    detail = chat_service.get_chat_detail(session, "alice", chat.id)
    assert [(m.role, m.content) for m in detail.messages if m.role == "user"] == [("user", "First message"), ("user", "Second message")]
    assert [m.role for m in detail.messages] == ["user", "assistant", "user", "assistant"]
    assert detail.chat.case_id == chat.case_id and detail.case.template.template_id == uid(1)
    chat_service.clear_chat(session, "alice", chat.id)
    after = chat_service.get_chat_detail(session, "alice", chat.id)
    assert after.messages == [] and after.case.template is not None  # the case details stay


def test_every_chat_is_linked_to_its_own_case(monkeypatch):
    session = wire(monkeypatch, FakeSession())
    one = chat_service.create_chat(session, "alice", None)
    assert chat_service.create_chat(session, "alice", None).id == one.id  # an empty chat is reused, never piled up
    session.messages.append(SimpleNamespace(chat_session_id=one.id))
    two = chat_service.create_chat(session, "alice", "Mine")
    assert one.case_id != two.case_id and two.title == "Mine" and one.title == "New chat"
    assert {c.id for c in chat_service.list_chats(session, "alice")} == {one.id, two.id}


def test_the_users_message_is_kept_when_the_model_is_down(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    with pytest.raises(PetitionLlmUnavailable):
        say(session, chat, FakePetitionLlm(error=PetitionLlmUnavailable("Claude is not connected")), "Saved anyway")
    assert [(m.role, m.content) for m in session.messages] == [("user", "Saved anyway")]
    assert session.cases[chat.case_id].template_id is None


# 20 a user cannot reach another user's data
def test_another_user_cannot_read_write_or_generate(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    llm = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, llm)
    with pytest.raises(chat_service.ChatNotFound):
        chat_service.get_chat_detail(session, "mallory", chat.id)
    with pytest.raises(chat_service.ChatNotFound):
        chat_service.clear_chat(session, "mallory", chat.id)
    before = len(session.messages)
    spy = FakePetitionLlm(facts(**CRUELTY))
    with pytest.raises(chat_service.ChatNotFound):
        say(session, chat, spy, user="mallory")
    assert spy.calls == [] and len(session.messages) == before
    for call in (lambda: case_service.edit_case(session, "mallory", chat.case_id, {"court_city": "X"}),
                 lambda: case_service.select_template(session, "mallory", chat.case_id, 1),
                 lambda: case_service.generate_document(session, "mallory", chat.case_id)):
        with pytest.raises(case_service.CaseNotFound):
            call()
    assert chat_service.list_chats(session, "mallory") == []


def test_unknown_ids_look_the_same_as_other_peoples_ids(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    with pytest.raises(chat_service.ChatNotFound):
        chat_service.get_chat_detail(session, "alice", 999999)


# editing
def test_edits_are_validated_and_apply_to_the_case(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    view = case_service.edit_case(session, "alice", chat.case_id, {"court_city": "Chennai", "court_fee_amount": 50})
    by_key = {f.key: f for f in view.fields}
    assert by_key["court_city"].value == "Chennai" and by_key["court_city"].missing is False
    with pytest.raises(case_service.InvalidChange) as caught:
        case_service.edit_case(session, "alice", chat.case_id, {"nope": 1, "marriage_date": "15-03-2010"})
    assert len(caught.value.problems) == 2
    assert "marriage_date" not in session.cases[chat.case_id].case_data["fields"]


def test_adding_children_turns_the_children_flag_on(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    say(session, chat, FakePetitionLlm(facts(**CRUELTY)))
    row = {"name": "Arun", "date_of_birth": "2011-02-10", "gender": "male"}
    case_service.edit_case(session, "alice", chat.case_id, {"children": [row]})
    assert session.cases[chat.case_id].case_data["fields"]["has_children"] is True


def test_changing_the_jurisdiction_selects_again(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"), rec(2, "ker_tpl", status="approved", jurisdiction="Kerala, India - Sub Court"))
    say(session, chat, FakePetitionLlm(facts(**{**CRUELTY, "jurisdiction": "Kerala"})))
    assert session.cases[chat.case_id].template_id == uid(2)
    case_service.edit_case(session, "alice", chat.case_id, {"jurisdiction": "Tamil Nadu"})
    assert session.cases[chat.case_id].template_id == uid(1)


# 8 logging
def test_nothing_about_the_client_is_logged(monkeypatch, caplog):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    secret = "SECRET-CLIENT-NAME-XYZ"
    with caplog.at_level(logging.DEBUG):
        say(session, chat, FakePetitionLlm(facts(**{**CRUELTY, "petitioner": {"full_name": secret, "address": "SECRET-ADDRESS"}})),
            f"My name is {secret}")
        case_service.edit_case(session, "alice", chat.case_id, {"court_city": "SECRET-CITY"})
    assert secret not in caplog.text and "SECRET-ADDRESS" not in caplog.text and "SECRET-CITY" not in caplog.text
    assert "My name is" not in caplog.text


def test_case_repository_queries_filter_by_user():
    """The real repository's SQL: every case, chat and document lookup carries the user id as a bound parameter."""
    from sqlalchemy.dialects import postgresql
    from app.petition.db.case_repository import CaseRepository

    class Recorder:
        statements: list = []

        def execute(self, stmt):
            self.statements.append(stmt)

            class Result:
                def scalar_one_or_none(self_inner):
                    return None
            return Result()

    session = Recorder()
    repo = CaseRepository(session)
    repo.get_case("alice", 5)
    repo.get_chat("alice", 5)
    repo.get_document("alice", 5)
    for stmt in session.statements:
        compiled = stmt.compile(dialect=postgresql.dialect())
        assert "user_id = %(user_id_1)s" in str(compiled) and compiled.params["user_id_1"] == "alice"
        assert "alice" not in str(compiled)


def test_a_question_with_only_one_possible_answer_is_never_asked(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    reply = say(session, chat, FakePetitionLlm(facts(petitioner={"full_name": "Meena"})))
    assert "Reply with the number" not in reply.assistant_message.content
    assert session.cases[chat.case_id].template_id == uid(1)  # the only petition, state and language were used


def test_the_divorce_template_also_reads_its_other_fields_from_the_chat(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="approved"))
    llm = FakePetitionLlm(facts(**CRUELTY))
    say(session, chat, llm, "Chennai court. No children. Petitioner's father is Sundaram.")
    llm.is_claude = True  # Claude reads every missing field at once
    say(session, chat, llm, "Chennai court. No children. Petitioner's father is Sundaram.")
    asked = llm.field_asks[-1]
    assert "court_city" in asked and "has_children" in asked and "No children." in asked
    assert "sensitive_allegations_approved" not in asked  # an approval is the lawyer's own decision, never read from text
