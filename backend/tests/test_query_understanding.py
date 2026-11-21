"""A4 step 1: language detection and query understanding (deterministic rules, English, Tamil and mixed)."""
import pytest

from app.rag.query.entities import extract_entities
from app.rag.query.language import detect_query_language
from app.rag.query.terms import content_terms, coverage, term_matches
from app.rag.query.understanding import compound_parts, question_type, requests_legal_advice, understand

# ---- language ----


@pytest.mark.parametrize("text, language", [
    ("When was the writ petition filed?", "english"),
    ("மனுதாரர் எப்போது மனு தாக்கல் செய்தார்?", "tamil"),
    ("WP 1234/2024 வழக்கில் மனுதாரர் என்ன நிவாரணம் கோருகிறார்?", "tamil"),  # a quoted case number does not make it mixed
    ("Hindu Marriage Act-ல் எந்த section குறிப்பிடப்பட்டுள்ளது?", "mixed"),
    ("court fee refund பற்றி மனுவில் என்ன உள்ளது?", "mixed"),
    ("", "unknown"), ("   ", "unknown"), ("12.03.2023 / 1234", "unknown"), ("???", "unknown"),
    ("What does the petition say? ஒரு", "english"),  # one stray Tamil word among many English ones is not meaningful mixing
])
def test_language_is_detected_from_words_of_each_script(text, language):
    assert detect_query_language(text) == language


def test_understanding_reports_the_language_and_never_changes_the_question():
    question = "  Hindu Marriage Act-ல் எந்த section குறிப்பிடப்பட்டுள்ளது?  "
    analysis = understand(question)
    assert analysis.language == "mixed" and question == "  Hindu Marriage Act-ல் எந்த section குறிப்பிடப்பட்டுள்ளது?  "
    assert understand("").language == "unknown" and understand("").question_type == "unclear" and understand("").ambiguous


# ---- question type ----

@pytest.mark.parametrize("text, kind", [
    ("Show me Tamil petitions about encroachment from 2023", "document_lookup"),
    ("List all affidavits in the Kumar matter", "document_lookup"),
    ("Compare the petitioner's claim and the respondent's reply", "comparative"),
    ("When was the notice sent?", "timeline"),
    ("மனு எப்போது தாக்கல் செய்யப்பட்டது?", "timeline"),
    ("How do I file a counter affidavit?", "procedural"),
    ("What is meant by mandamus?", "definitional"),
    ("Who is the respondent in WP 1234/2024?", "entity_lookup"),
    ("மனுதாரர் யார்?", "entity_lookup"),
    ("What relief does the petitioner seek?", "factual"),
    ("மனுதாரர் என்ன நிவாரணம் கோருகிறார்?", "factual"),
    ("encroachment survey number boundary dispute", "factual"),
    ("hmm", "unclear"),
])
def test_question_types(text, kind):
    assert question_type(text) == kind


# ---- flags ----

@pytest.mark.parametrize("text, advice", [
    ("Should the petitioner file an appeal?", True), ("What should I do next?", True), ("Can we win this case?", True),
    ("Please advise on the next steps", True), ("நான் என்ன செய்ய வேண்டும்?", True), ("இதற்கு ஆலோசனை தேவை", True),
    ("What advice did the court give the parties?", False), ("Did the advocate advise a settlement?", False),
    ("When was the notice sent?", False),
])
def test_requests_for_legal_advice_are_recognised_and_questions_about_advice_are_not(text, advice):
    assert requests_legal_advice(text) is advice


def test_general_law_questions_are_flagged_as_not_answerable_from_the_documents():
    assert understand("What is the limitation period for filing a writ petition in India?").answerable_from_documents is False
    assert understand("What is the limitation period mentioned in this petition?").answerable_from_documents is True
    assert understand("When was the notice in WP 1234/2024 sent?").answerable_from_documents is True


@pytest.mark.parametrize("text", ["what about it?", "and this?", "why", "it", "hmm"])
def test_vague_questions_are_marked_ambiguous(text):
    assert understand(text).ambiguous


def test_clear_questions_are_not_ambiguous():
    assert not understand("When was the encroachment notice sent to the respondent?").ambiguous


def test_compound_questions_are_marked_for_decomposition_and_simple_ones_are_not():
    compare = "Compare the petitioner's claim, the respondent's reply and the court's order on the encroachment notice"
    assert compound_parts(compare) == ["the petitioner's claim about the encroachment notice", "the respondent's reply about the encroachment notice",
                                       "the court's order about the encroachment notice"]
    assert understand(compare).needs_decomposition
    assert compound_parts("When was the notice sent? Who received the notice?") == ["When was the notice sent?", "Who received the notice?"]
    assert not understand("When was the encroachment notice sent?").needs_decomposition
    assert compound_parts("Compare the petition") == []


# ---- entities ----

def kinds(text):
    return [(e.kind, e.value, e.certain) for e in extract_entities(text)]


def test_case_numbers_are_found_in_every_common_shape_and_normalised_like_ingestion():
    assert ("case_number", "WP 1234/2024", True) in kinds("What happened in W.P. No. 1234 of 2024?")
    assert ("case_number", "WP 1234/2024", True) in kinds("status of wp 1234/2024")
    assert ("case_number", "HMOP 55/2023", True) in kinds("H.M.O.P. No. 55 of 2023 hearing")


def test_dates_are_entities_but_never_certain_filters():
    found = kinds("What did the notice dated 12.03.2023 say?")
    assert ("date", "12.03.2023", False) in found and not any(k == "year" for k, _, _ in found)


def test_a_year_is_certain_only_when_written_as_a_period():
    assert ("year", "2023", True) in kinds("Show me Tamil petitions about encroachment from 2023")
    assert ("year", "2023", True) in kinds("2023 ஆம் ஆண்டு மனுக்கள்")
    assert ("year", "2023", False) in kinds("petition 2023 encroachment")


def test_courts_sections_statutes_and_parties_are_found():
    found = kinds("Did the Madras High Court apply section 13 of the Hindu Marriage Act for petitioner Rajan Kumar against Selvi?")
    assert ("court", "High Court", True) in found and ("section", "13", False) in found
    assert ("statute", "Hindu Marriage Act", False) in found and ("party", "Rajan Kumar", False) in found
    assert ("party", "Rajan", False) in kinds("Rajan vs Kumar") and ("court", "Family Court", True) in kinds("குடும்ப நல நீதிமன்ற உத்தரவு")


def test_document_type_is_certain_only_for_a_request_for_documents_of_that_type():
    assert ("document_type", "petition", True) in kinds("Show me petitions about encroachment")
    assert ("document_type", "petition", False) in kinds("What does the petition say about the fee?")
    assert not [k for k in kinds("What did the order say?") if k[0] == "document_type"]  # "order" alone is an everyday word


def test_a_requested_document_language_is_found_and_answer_language_wishes_are_not_certain():
    assert ("language", "tamil", True) in kinds("Show me Tamil petitions about encroachment")
    assert ("language", "tamil", False) in kinds("Explain the fee refund in Tamil")


def test_extraction_never_invents_entities():
    assert extract_entities("What relief does the petitioner seek?") == []
    assert extract_entities("") == []


# ---- terms ----

def test_content_terms_drop_stop_words_in_both_languages_and_keep_order():
    assert content_terms("When was the writ petition filed by Rajan?") == ["writ", "petition", "filed", "rajan"]
    assert content_terms("மனுதாரர் என்ன நிவாரணம் கோருகிறார்?") == ["மனுதாரர்", "நிவாரணம்", "கோருகிறார்"]


def test_word_forms_match_in_english_and_tamil_but_unrelated_words_do_not():
    assert term_matches("petition", {"petitioner"}) and term_matches("மனு", {"மனுவை"}) and term_matches("மனுவில்", {"மனு"})
    assert not term_matches("petition", {"pension"}) and not term_matches("மன", {"மனுவை"}) and not term_matches("fee", {"feet"})
    assert coverage(["writ", "petition"], "The writ petitioner") == 1.0 and coverage([], "anything") == 1.0


def test_an_advice_question_is_refused_in_code_before_any_search():
    from app.rag.models import RagContext, RagRequest, UserScope
    from app.rag.query.understand_stage import UnderstandStage
    from app.rag.settings import RagSettings
    ctx = RagContext(request=RagRequest(question="Should the petitioner file an appeal against the order?"), scope=UserScope(username="u", role="viewer"))
    done = UnderstandStage(RagSettings()).run(ctx)
    assert done.stop_reason == "advice_not_permitted" and done.answer.answer is None and done.answer.citations == []
    allowed = UnderstandStage(RagSettings(allow_legal_advice=True)).run(ctx)
    assert allowed.stop_reason is None
    factual = UnderstandStage(RagSettings()).run(ctx.but(request=RagRequest(question="What did the lawyer advise in the notice?")))
    assert factual.stop_reason is None


def test_common_tamil_and_mixed_ways_of_asking_for_advice_are_recognised():
    from app.rag.query.understanding import requests_legal_advice
    for question in ("மனுதாரர் மேல்முறையீடு செய்ய வேண்டுமா?", "நாங்கள் வழக்கை வாபஸ் பெறலாமா? செய்யலாமா?", "சமரசம் செய்வது நல்லதா?",
                     "இந்த வழக்கில் வெல்ல முடியுமா?", "Petitioner appeal file செய்ய வேண்டுமா?"):
        assert requests_legal_advice(question), question
    for question in ("எதிர்மனுதாரருக்கு அறிவிப்பு எப்போது அனுப்பப்பட்டது?", "மனுதாரர் என்ன நிவாரணம் கோருகிறார்?"):
        assert not requests_legal_advice(question), question
