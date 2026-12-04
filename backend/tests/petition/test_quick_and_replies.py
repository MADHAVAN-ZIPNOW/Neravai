"""The lawyer's own Tamil test, the instant rule-based reader, and the one-template shortcut."""
import pytest

from app.petition.services import chat_service
from app.petition.services.assistant_replies import reply_language
from app.petition.services.quick_facts import quick_parse
from tests.petition.assistant_helpers import FakePetitionLlm, FakeSession, definition, facts, rec, wire
from tests.petition.fakes import uid


def quick_extract(text):
    """The facts part of quick_parse (None when the text is not a list of labelled details)."""
    result = quick_parse(text)
    return result.facts if result else None


TAMIL_MESSAGE = ("விவாகரத்து மனு தயார் செய்ய வேண்டும்.\n"
                 "மனுதாரர் பெயர்: சோதனை மனுதாரர்\n"
                 "எதிர்மனுதாரர் பெயர்: சோதனை எதிர்மனுதாரர்")
EXPECTED_TAMIL_REPLY = """தமிழ்நாடு கீழ் நீதிமன்றத்திற்கான கொடுமை காரணத்திலான தகராறு விவாகரத்து மனுவை தயார் செய்ய உதவ முடியும்.

தற்போது கிடைத்த விவரங்கள்:
- மனுதாரர் பெயர்: சோதனை மனுதாரர்
- எதிர்மனுதாரர் பெயர்: சோதனை எதிர்மனுதாரர்

தயவுசெய்து பின்வரும் விவரங்களை வழங்கவும்:
1. திருமண நாள்
2. திருமணம் நடந்த இடம்
3. மனுதாரர் வயது
4. மனுதாரர் முகவரி
5. எதிர்மனுதாரர் வயது
6. எதிர்மனுதாரர் முகவரி
7. கொடுமை தொடர்பான நிகழ்வுகள்
8. பிரிந்து வாழத் தொடங்கிய நாள்"""
MISSING_PANEL = ["திருமண நாள்", "திருமணம் நடந்த இடம்", "மனுதாரர் வயது", "மனுதாரர் முகவரி", "எதிர்மனுதாரர் வயது",
                 "எதிர்மனுதாரர் முகவரி", "கொடுமை தொடர்பான நிகழ்வுகள்", "பிரிந்து வாழத் தொடங்கிய நாள்"]


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")


def start(monkeypatch, *records):
    session = wire(monkeypatch, FakeSession(records, {r.template_id: definition(r.status, template_id=r.template_id) for r in records}))
    return session, chat_service.create_chat(session, "alice", None)


# the lawyer's Tamil test
def test_the_tamil_test_message_gets_the_expected_reply_without_calling_the_model(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    model = FakePetitionLlm(facts())
    reply = chat_service.send_message(session, model, "alice", chat.id, TAMIL_MESSAGE)
    assert reply.assistant_message.content == EXPECTED_TAMIL_REPLY
    assert model.calls == []  # simple message: read by rules, instantly


def test_the_right_hand_panel_lists_exactly_the_missing_details_in_tamil(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    view = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, TAMIL_MESSAGE).case
    assert [f.label_ta for f in view.fields if f.group == "chat" and f.missing] == MISSING_PANEL
    assert view.template.template_name == "tn_divorce_contested_13_1_ia_tamil" and view.can_generate is False


def test_it_does_not_create_the_petition_immediately(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, TAMIL_MESSAGE)
    assert session.documents == {} and session.cases[chat.case_id].status == "collecting"


def test_details_given_later_move_from_the_missing_list_to_the_known_list(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, TAMIL_MESSAGE)
    reply = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id,
                                      "திருமண நாள்: 15.03.2010\nமனுதாரர் வயது: 40")
    text = reply.assistant_message.content
    assert "- திருமண நாள்: 15.03.2010" in text and "- மனுதாரர் வயது: 40" in text
    assert "1. திருமணம் நடந்த இடம்" in text and "திருமண நாள்\n" not in text.split("தயவுசெய்து")[1]
    assert "தமிழ்நாடு கீழ் நீதிமன்றத்திற்கான" not in text  # the introduction is only given once
    assert session.cases[chat.case_id].case_data["facts"]["marriage"]["date"] == "2010-03-15"


# one template: it is used without asking
def test_the_only_divorce_template_is_used_when_the_request_is_general(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    reply = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "I need a divorce petition.")
    case = session.cases[chat.case_id]
    assert (case.template_id, case.petition_type, case.language) == (uid(1), "divorce_contested_cruelty", "tamil")
    assert reply.assistant_message.content.startswith("I can help prepare a contested divorce petition")


def test_a_request_for_another_kind_of_petition_does_not_use_it(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    reply = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "I need a bail petition.")
    assert session.cases[chat.case_id].template_id is None and reply.case.status != "ready"


def test_two_divorce_templates_are_not_guessed_between(monkeypatch):
    session, chat = start(monkeypatch, rec(1, "tn_a", status="draft"),
                          rec(2, "tn_b", status="draft", petition_type="divorce_mutual_consent"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "I need a divorce petition.")
    assert session.cases[chat.case_id].template_id is None


def test_asking_for_english_when_only_a_tamil_template_exists_says_so(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    reply = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "I need a divorce petition in English.")
    assert "Note: the only template available is in Tamil." in reply.assistant_message.content


# reply language follows the lawyer
@pytest.mark.parametrize("text,case_language,expected", [
    ("விவாகரத்து மனு வேண்டும்", None, "ta"), ("I need a divorce petition", "tamil", "en"),
    ("My name is மீனா, I need a petition", None, "en"), ("40", "tamil", "ta"), ("40", None, "en"),
])
def test_the_reply_language_follows_the_message(text, case_language, expected):
    assert reply_language(text, case_language) == expected


# the instant reader
def test_labelled_lines_are_read_without_the_model():
    out = quick_extract("Petitioner name: Meena\nPetitioner age: 40\nMarriage date: 15.03.2010\nSeparation date: 2023-06-01")
    assert (out.petitioner.full_name, out.petitioner.age, out.marriage.date, out.separation_date) == ("Meena", 40, "2010-03-15", "2023-06-01")


def test_tamil_labels_work_too():
    out = quick_extract("பிரிந்து வாழத் தொடங்கிய நாள்: 01.06.2023\nகொடுமை தொடர்பான நிகழ்வுகள்: மாதிரி நிகழ்வு\nமொழி: தமிழ்")
    assert out.separation_date == "2023-06-01" and out.grounds_facts_input == "மாதிரி நிகழ்வு" and out.language == "tamil"


def test_the_label_must_match_exactly_so_the_respondent_is_not_mistaken_for_the_petitioner():
    out = quick_extract("எதிர்மனுதாரர் பெயர்: ரவி")
    assert out.respondent.full_name == "ரவி" and out.petitioner.full_name is None


@pytest.mark.parametrize("text", [
    "My name is Meena and I married Ravi on 15 March 2010 in Chennai.",          # free text: needs the model
    "Petitioner age: forty", "Marriage date: 31.02.2010",                         # cannot be read exactly
    "hello", "", "I need a divorce petition and here is a long story " + "x" * 120,
    "I need a divorce petition. Married 2010.",                                   # digits in free text
])
def test_anything_else_goes_to_the_model(text):
    assert quick_extract(text) is None


def test_a_short_request_alone_is_read_by_rules():
    out = quick_extract("I need a divorce petition.")
    assert out is not None and out.petitioner.full_name is None


def test_free_text_still_uses_the_model(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    model = FakePetitionLlm(facts(petitioner={"full_name": "Meena"}))
    chat_service.send_message(session, model, "alice", chat.id, "My name is Meena and I need a divorce.")
    assert len(model.calls) == 1


# the 19 details that used to need the edit form can be typed as labelled lines too
from datetime import date, timedelta  # noqa: E402

from app.petition.services.quick_form_fields import FormLines  # noqa: E402

CHAT_BLOCK = """விவாகரத்து மனு தயார் செய்ய வேண்டும்.
மனுதாரர் பெயர்: சோதனை மனுதாரர்
எதிர்மனுதாரர் பெயர்: சோதனை எதிர்மனுதாரர்
திருமண நாள்: 12.06.2015
திருமணம் நடந்த இடம்: சென்னை
மனுதாரர் வயது: 40
மனுதாரர் முகவரி: சோதனை தெரு, சென்னை
எதிர்மனுதாரர் வயது: 45
எதிர்மனுதாரர் முகவரி: சோதனை தெரு, சென்னை
கொடுமை தொடர்பான நிகழ்வுகள்: சோதனைக்காக வழங்கப்பட்ட உண்மைகள்
பிரிந்து வாழத் தொடங்கிய நாள்: 01.01.2025"""


def form_block(signing: str) -> str:
    return f"""நீதிமன்ற நகரம்: சென்னை
மனுதாரர் உறவு: குமார் மனைவி
எதிர்மனுதாரர் உறவு: முருகன் குமாரர்
மனுதாரர் உறவு சுருக்கம்: க/பெ. குமார்
எதிர்மனுதாரர் உறவு சுருக்கம்: த/பெ. முருகன்
வழக்கறிஞர் பெயர்: சோதனை வழக்கறிஞர்
வழக்கறிஞர் பதிவு எண்: XX/0000/0000
வழக்கறிஞர் நிறுவனம்: சோதனை நிறுவனம்
வழக்கறிஞர் நிறுவன முகவரி: சோதனை சாலை, சென்னை
சீர்வரிசை குறிப்பிட வேண்டுமா: இல்லை
குழந்தை: அருண், 10.02.2016, ஆண்
கடுமையான குற்றச்சாட்டுகளுக்கு ஒப்புதல்: இல்லை
வீட்டை விட்டு சென்றவர்: எதிர்மனுதாரர்
வழக்கு மூலம் சுருக்கம்: சோதனை காரணம் காலம் முதலும்
மனுதாரர் வசிக்கும் இடம்: சோதனை கிராமத்தில்
நீதிமன்ற கட்டணம்: 50
கையொப்பமிடும் தேதி: {signing}
கையொப்பமிடும் இடம்: சென்னை
ஆவணம்: திருமண அழைப்பிதழ், 12.06.2015, அசல்
ஆவணம்: குடும்ப அட்டை, , நகல்"""


def tomorrow() -> str:
    return (date.today() + timedelta(days=1)).strftime("%d.%m.%Y")


def test_every_form_detail_can_be_read_from_labelled_lines():
    result = quick_parse(form_block(tomorrow()))
    assert result is not None and result.form.problems == [] and result.facts.petitioner.full_name is None
    fields = result.form.fields
    assert fields["court_city"] == "சென்னை" and fields["court_fee_amount"] == 50 and fields["has_dowry_details"] is False
    assert fields["who_left_matrimonial_home"] == "respondent_left" and fields["sensitive_allegations_approved"] is False
    assert fields["children"] == [{"name": "அருண்", "date_of_birth": "2016-02-10", "gender": "male"}] and fields["has_children"] is True
    assert fields["documents"] == [
        {"document_name": "திருமண அழைப்பிதழ்", "document_date": "2015-06-12", "document_type": "original", "serial_number": 1},
        {"document_name": "குடும்ப அட்டை", "document_date": None, "document_type": "photocopy", "serial_number": 2}]
    assert len(fields) == 20  # the 19 form details; one child line sets both the children list and the has_children flag


@pytest.mark.parametrize("line,label", [
    ("நீதிமன்ற கட்டணம்: ஐம்பது", "நீதிமன்ற கட்டணம்"), ("கையொப்பமிடும் தேதி: 31.02.2030", "கையொப்பமிடும் தேதி"),
    ("சீர்வரிசை குறிப்பிட வேண்டுமா: ஒருவேளை", "சீர்வரிசை குறிப்பிட வேண்டுமா"),
    ("வீட்டை விட்டு சென்றவர்: யாரோ", "வீட்டை விட்டு சென்றவர்"), ("குழந்தை: அருண்", "குழந்தை"),
    ("ஆவணம்: குடும்ப அட்டை, , சான்று", "ஆவணம்"),
])
def test_a_form_line_that_cannot_be_read_is_reported_not_guessed(line, label):
    result = quick_parse(line)
    assert result is not None and result.form.problems == [label] and result.form.fields == {}


def test_english_labels_work():
    form = FormLines()
    assert form.add("court city", "Chennai") and form.add("court fee", "50") and form.add("who left home", "respondent")
    assert form.fields == {"court_city": "Chennai", "court_fee_amount": 50, "who_left_matrimonial_home": "respondent_left"}
    assert not form.add("something else", "x")


def test_the_whole_petition_can_be_filled_by_pasting_two_blocks(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    model = FakePetitionLlm(facts())
    first = chat_service.send_message(session, model, "alice", chat.id, CHAT_BLOCK)
    assert "மற்ற விவரங்களை" in first.assistant_message.content and "(19)" in first.assistant_message.content
    second = chat_service.send_message(session, model, "alice", chat.id, form_block(tomorrow()))
    assert second.case.missing == [] and second.case.can_generate is True
    assert "தேவையான அனைத்து விவரங்களும் சேகரிக்கப்பட்டன. மனுவை உருவாக்கலாமா?" in second.assistant_message.content
    assert model.calls == [] and session.cases[chat.case_id].status == "ready"
    saved = session.cases[chat.case_id].case_data["fields"]
    assert saved["court_city"] == "சென்னை" and saved["has_children"] is True and len(saved["documents"]) == 2


def test_a_line_that_cannot_be_read_is_named_in_the_reply(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, CHAT_BLOCK)
    reply = chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "நீதிமன்ற கட்டணம்: ஐம்பது\nநீதிமன்ற நகரம்: சென்னை")
    assert "இந்த வரிகளைப் படிக்க முடியவில்லை" in reply.assistant_message.content and "நீதிமன்ற கட்டணம்" in reply.assistant_message.content
    saved = session.cases[chat.case_id].case_data["fields"]
    assert saved["court_city"] == "சென்னை" and "court_fee_amount" not in saved  # the good line is kept, the bad one is not


def test_an_invalid_value_for_the_template_is_not_saved(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, CHAT_BLOCK)
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "குழந்தை: அருண், 10.02.2016, ஆண்")
    saved = session.cases[chat.case_id].case_data["fields"]
    assert saved["children"][0]["name"] == "அருண்" and saved["has_children"] is True


# lines left blank, and the word "null" - what the lawyer's own screen showed
BLANK_CHAT_BLOCK = """விவாகரத்து மனு தயார் செய்ய வேண்டும்.
மனுதாரர் பெயர்: 
எதிர்மனுதாரர் பெயர்: 
திருமண நாள்: 12.06.2015
திருமணம் நடந்த இடம்: 
மனுதாரர் வயது: 
மனுதாரர் முகவரி: 
எதிர்மனுதாரர் வயது: 
எதிர்மனுதாரர் முகவரி: 
கொடுமை தொடர்பான நிகழ்வுகள்: 
பிரிந்து வாழத் தொடங்கிய நாள்: 01.01.2025"""
BLANK_FORM_BLOCK = """நீதிமன்ற நகரம்: 
மனுதாரர் உறவு: 
வழக்கறிஞர் பெயர்: 
நீதிமன்ற கட்டணம்: 
கையொப்பமிடும் தேதி: 
ஆவணம்: 
குழந்தை: """


def test_lines_left_blank_are_ignored_and_the_model_is_not_called(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    model = FakePetitionLlm(facts())
    reply = chat_service.send_message(session, model, "alice", chat.id, BLANK_CHAT_BLOCK)
    text = reply.assistant_message.content
    assert model.calls == [] and "null" not in text.lower() and "படிக்க முடியவில்லை" not in text
    known_part = text.split("தயவுசெய்து")[0]
    assert "- திருமண நாள்: 12.06.2015" in known_part and "- பிரிந்து வாழத் தொடங்கிய நாள்: 01.01.2025" in known_part
    assert "மனுதாரர் பெயர்:" not in known_part  # blank, so still to be asked for
    assert "1. மனுதாரர் பெயர்" in text and "2. எதிர்மனுதாரர் பெயர்" in text


def test_blank_form_lines_are_not_errors(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, BLANK_CHAT_BLOCK)
    model = FakePetitionLlm(facts())
    reply = chat_service.send_message(session, model, "alice", chat.id, BLANK_FORM_BLOCK)
    assert model.calls == [] and "படிக்க முடியவில்லை" not in reply.assistant_message.content
    assert session.cases[chat.case_id].case_data.get("fields", {}) == {}  # nothing was invented from empty lines


def test_a_blank_line_does_not_erase_a_value_given_earlier(monkeypatch):
    session, chat = start(monkeypatch, rec(1, status="draft"))
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "மனுதாரர் பெயர்: சோதனை மனுதாரர்\nவிவாகரத்து மனு தயார் செய்ய வேண்டும்.")
    chat_service.send_message(session, FakePetitionLlm(facts()), "alice", chat.id, "மனுதாரர் பெயர்: ")
    assert session.cases[chat.case_id].case_data["facts"]["petitioner"]["full_name"] == "சோதனை மனுதாரர்"


@pytest.mark.parametrize("word", ["null", "None", "NULL", "n/a", "N/A", " nil ", "unknown", "not provided", "-", ""])
def test_words_the_model_writes_for_nothing_never_become_facts(word):
    out = facts(petition_type=word, jurisdiction=word, language=word, petitioner={"full_name": word, "age": word, "address": word},
                respondent={"full_name": word}, marriage={"date": word, "place": word}, separation_date=word,
                children=[{"name": word, "date_of_birth": word, "gender": word}], grounds=[word, "cruelty"],
                grounds_facts_input=word)
    assert out.petitioner.full_name is None and out.petitioner.age is None and out.marriage.place is None
    assert out.marriage.date is None and out.separation_date is None and out.language is None
    assert out.petition_type is None and out.grounds_facts_input is None and out.grounds == ["cruelty"]
    assert out.children[0].name is None and out.children[0].gender is None


def test_the_word_null_already_stored_in_an_old_chat_is_treated_as_missing():
    from app.petition.services.case_facts import is_blank, facts_to_fields
    assert is_blank("null") and is_blank("None") and not is_blank("சென்னை") and not is_blank(0)
    assert facts_to_fields({"petitioner": {"full_name": "null", "age": 40}, "marriage": {"place": "null"}}) == {"petitioner_age": 40}


def test_real_values_that_look_a_little_like_those_words_are_kept():
    out = facts(petitioner={"full_name": "Nilanjana", "address": "Nil Street, Chennai"}, marriage={"place": "Unity Hall"})
    assert out.petitioner.full_name == "Nilanjana" and out.petitioner.address == "Nil Street, Chennai" and out.marriage.place == "Unity Hall"


def test_a_label_with_nothing_after_it_is_simple_and_empty():
    out = quick_extract("Petitioner name:")
    assert out is not None and out.petitioner.full_name is None
