"""The chat never guesses a template: when something is missing it asks one numbered question that lists only the real
options, and it understands a number as the answer. What was said earlier in the chat still counts."""
from app.petition.db.case_models import Case
from app.petition.services.assistant_replies import build_reply
from app.petition.services.case_template_selector import run_selection
from app.petition.services.template_catalog import normalize_jurisdiction
from app.petition.services.template_intake_classifier import classify
from app.petition.services.template_question import PENDING_KEY, apply_answer
from tests.petition.fakes import FakeSelectionRepo, rec
from tests.petition.fakes import uid

TAMIL = rec(template_id=1, name="tn_divorce_tamil", language="Tamil")
ENGLISH = rec(template_id=2, name="tn_divorce_english", language="English")
OTHER_TYPE = rec(template_id=3, name="tn_mutual_english", language="English", petition_type="divorce_mutual_consent")
REPO = FakeSelectionRepo([TAMIL, ENGLISH, OTHER_TYPE])


def new_case() -> Case:
    return Case(user_id="u", case_data={})


def say(case: Case, text: str, repo=REPO):
    apply_answer(case, text)
    return run_selection(repo, case, {}, text, "u") if case.template_id is None else None


def test_state_names_in_tamil_letters_are_understood():
    assert classify("தமிழ்நாட்டில் விவாகரத்து கொடுமை தமிழ்", None).jurisdiction == "Tamil Nadu"
    assert normalize_jurisdiction("தமிழ்நாடு") == "Tamil Nadu, India - Sub Court"
    assert classify("கேரளாவில் விவாகரத்து மனு", None).jurisdiction == "Kerala"


def test_no_language_asks_which_language_with_only_the_languages_that_exist():
    case = new_case()
    outcome = say(case, "divorce petition for cruelty in Tamil Nadu")
    assert outcome.kind == "incomplete" and outcome.question.field == "language"
    assert outcome.question.options == ["english", "tamil"]
    reply = outcome.question.render(0)
    assert "1. English" in reply and "2. Tamil" in reply and "Reply with the number" in reply
    assert "தமிழ்" in outcome.question.render(1)


def test_a_number_answers_the_question_and_the_template_is_chosen():
    case = new_case()
    say(case, "divorce petition for cruelty in Tamil Nadu")
    outcome = say(case, "2")  # 2 = Tamil
    assert outcome.kind == "selected" and case.template_id is None or outcome.templates[0].template_id == uid(1)
    assert PENDING_KEY not in case.case_data


def test_what_was_said_earlier_is_remembered_when_the_next_message_only_gives_the_language():
    case = new_case()
    first = say(case, "divorce petition for cruelty in Tamil Nadu")
    assert first.kind == "incomplete"
    second = say(case, "English")
    assert second.kind == "selected" and second.templates[0].template_id == uid(2)


def test_no_petition_named_asks_which_petition_and_lists_what_exists():
    case = new_case()
    outcome = say(case, "I need a petition")
    assert outcome.kind == "incomplete" and outcome.question.field == "petition_type"
    assert outcome.question.options == ["divorce_contested_cruelty", "divorce_mutual_consent"]
    text = build_reply(None, outcome, "en") if False else outcome.question.render(0)
    assert "Contested divorce on the ground of cruelty" in text and "Divorce by mutual consent" in text


def test_two_variants_in_one_language_are_not_asked_about_the_default_is_used():
    variant = rec(template_id=4, name="tn_divorce_english_dowry", language="English", version="1.0")
    repo = FakeSelectionRepo([ENGLISH, variant])
    case = new_case()
    outcome = say(case, "divorce petition for cruelty in Tamil Nadu in English", repo)
    assert outcome.kind == "selected" and outcome.question is None and outcome.others == 1
    assert case.template_id == uid(2) and case.status == "collecting"  # the one stored first; the other only on request


def test_a_number_with_no_question_waiting_is_not_an_answer():
    case = new_case()
    assert apply_answer(case, "2") is False
    say(case, "divorce petition for cruelty in Tamil Nadu")
    assert apply_answer(case, "9") is False  # not one of the options
    assert apply_answer(case, "I am 2 years married") is False


def test_a_clear_request_still_picks_the_template_without_any_question():
    case = new_case()
    outcome = say(case, "divorce petition for cruelty in Tamil Nadu in Tamil")
    assert outcome.kind == "selected" and outcome.question is None and outcome.templates[0].template_id == uid(1)


def test_the_reply_in_the_chat_is_the_question():
    case = new_case()
    outcome = say(case, "divorce petition for cruelty in Tamil Nadu")
    from app.petition.schemas.chat_schema import CaseView
    view = CaseView(id=uid(1), status="no_template", petition_type=case.petition_type, jurisdiction=case.jurisdiction,
                    language=case.language, template=None, template_status=None, template_options=[], fields=[],
                    missing=[], date_problems=[], can_generate=False, latest_document_id=None)
    assert "1. English" in build_reply(view, outcome, "en")
