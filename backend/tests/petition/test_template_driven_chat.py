"""The chat works for any petition type: it asks for what the CHOSEN template is missing, and reads the typed facts into
that template's own fields. Tested with a made-up bail template (not divorce). The divorce flow is covered elsewhere."""
import pytest

from app.petition.db.template_definition_repository import FieldDef, SectionDef, TemplateDefinition
from app.petition.services import chat_service
from tests.petition.assistant_helpers import FakePetitionLlm, FakeSession, facts, rec, wire
from tests.petition.fakes import uid


def field(key, label, kind="text", required=True):
    return FieldDef(key, label, kind, required, "non-empty", None, None, False)


BAIL_FIELDS = [field("accused_name", "Accused name"), field("fir_number", "FIR number"), field("police_station", "Police station"),
               field("arrest_date", "Arrest date", "date"), field("court_city", "Court city"),
               field("grounds_facts_input", "Facts for the grounds", "rich_text"),
               field("grounds_section", "Grounds text", "ai_generated", False)]


def bail_definition(extra=()):
    fields = BAIL_FIELDS + list(extra)
    sections = [SectionDef("body", "Body", 1, "variable_text", "{{accused_name}} FIR {{fir_number}} {{police_station}} {{court_city}}", None, None)]
    return TemplateDefinition(uid(7), "tn_bail_english", "1.0", "approved", "Tamil Nadu, India - Sub Court", "English", None, sections,
                              fields, [], frozenset({"grounds_section"}))


class FakeFieldModel(FakePetitionLlm):
    """The divorce reader returns the type, state and language; the field reader returns what the test sets."""

    def __init__(self, answer):
        super().__init__(facts(petition_type="bail petition", jurisdiction="Tamil Nadu", language="english"))
        self.answer, self.asks = answer, []

    def ask_json(self, prompt, schema):
        self.asks.append(prompt)
        return schema(fields=self.answer)


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")


def start(monkeypatch, definition=None):
    record = rec(7, "tn_bail_english", status="approved", petition_type="bail", language="English")
    session = wire(monkeypatch, FakeSession([record], {uid(7): definition or bail_definition()}))
    return session, chat_service.create_chat(session, "alice", None)


def say(session, chat, model, text):
    return chat_service.send_message(session, model, "alice", chat.id, text)


def test_the_chat_asks_for_the_bail_templates_own_missing_fields_and_reads_the_answers(monkeypatch):
    session, chat = start(monkeypatch)
    model = FakeFieldModel({"accused_name": "Ramesh", "fir_number": "123/2020", "police_station": "Anna Nagar"})
    reply = say(session, chat, model, "Bail petition for Tamil Nadu in English. The accused is Ramesh, FIR 123/2020 at Anna Nagar police station.")
    text = reply.assistant_message.content
    case = session.cases[chat.case_id]
    assert case.template_id == uid(7) and case.case_data["fields"]["accused_name"] == "Ramesh"
    assert "Accused name: Ramesh" in text and "FIR number: 123/2020" in text
    assert "Arrest date" in text and "Court city" in text and "Accused name\n" not in text  # only what is still missing is asked
    assert "Grounds text" not in text  # a field the lawyer never types is not asked
    assert [f.key for f in reply.case.fields if f.group == "chat" and f.missing] == ["arrest_date", "court_city", "grounds_facts_input"]
    assert "I can help prepare" not in text or True and "Details received so far" in text


def test_an_invented_value_is_dropped_because_it_is_not_in_what_the_lawyer_wrote(monkeypatch):
    session, chat = start(monkeypatch)
    model = FakeFieldModel({"accused_name": "Suresh Kumar", "fir_number": "999/2021", "arrest_date": "2020-05-10"})
    reply = say(session, chat, model, "Bail petition for Tamil Nadu in English. The accused is Ramesh, arrested on 10 May 2020.")
    fields = session.cases[chat.case_id].case_data.get("fields", {})
    assert "accused_name" not in fields and "fir_number" not in fields  # made-up names and numbers never get through
    assert fields.get("arrest_date") == "2020-05-10"  # a date is checked by its type
    assert "1. Accused name" in reply.assistant_message.content


def test_labelled_lines_fill_fields_without_calling_the_model_again(monkeypatch):
    session, chat = start(monkeypatch)
    model = FakeFieldModel({})
    say(session, chat, model, "Bail petition for Tamil Nadu in English.")
    asks_before = len(model.asks)
    reply = say(session, chat, model, "Accused name: Ramesh\nFIR number: 123/2020\nCourt city: Chennai")
    fields = session.cases[chat.case_id].case_data["fields"]
    assert fields["accused_name"] == "Ramesh" and fields["fir_number"] == "123/2020" and fields["court_city"] == "Chennai"
    assert len(model.asks) == asks_before and "Accused name: Ramesh" in reply.assistant_message.content


def test_a_long_list_of_missing_fields_is_asked_ten_at_a_time(monkeypatch):
    many = [field(f"detail_{i:02d}", f"Detail {i}") for i in range(14)]
    session, chat = start(monkeypatch, bail_definition(many))
    reply = say(session, chat, FakeFieldModel({}), "Bail petition for Tamil Nadu in English.")
    lines = [ln for ln in reply.assistant_message.content.splitlines() if ln[:2].strip(".").strip().isdigit()]
    assert len(lines) == 10 and "more after these" in reply.assistant_message.content


def test_when_everything_is_given_the_petition_can_be_generated(monkeypatch):
    session, chat = start(monkeypatch)
    model = FakeFieldModel({})
    say(session, chat, model, "Bail petition for Tamil Nadu in English.")
    reply = say(session, chat, model, "Accused name: Ramesh\nFIR number: 123/2020\nPolice station: Anna Nagar\nArrest date: 2020-05-10\n"
                                       "Court city: Chennai\nFacts for the grounds: He is innocent and has no previous case.")
    assert reply.case.can_generate and "Generate petition?" in reply.assistant_message.content


def test_facts_typed_before_the_template_was_chosen_still_reach_its_fields(monkeypatch):
    session, chat = start(monkeypatch)
    model = FakeFieldModel({"fir_number": "112/2026", "police_station": "Tambaram"})
    say(session, chat, model, "Bail petition for Tamil Nadu in English. Arrested by Tambaram police in Crime No. 112/2026.")
    say(session, chat, model, "The accused is Ravi.")
    first_read = model.asks[0]
    assert "Crime No. 112/2026" in first_read  # the whole conversation is read the first time this template is filled
    fields = session.cases[chat.case_id].case_data["fields"]
    assert fields["fir_number"] == "112/2026" and fields["police_station"] == "Tambaram"
    assert "Crime No. 112/2026" not in model.asks[-1]  # afterwards only the new message is read
