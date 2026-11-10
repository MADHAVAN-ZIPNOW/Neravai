"""The three examples are the ones in the intake-classification prompt."""
import pytest

from app.petition.schemas.template_select_schema import ClassifyResult
from app.petition.services.template_intake_classifier import CONFIDENCE_FLOOR, classify

CATEGORIES = ["divorce_contested_cruelty_13_1_ia_tamil", "maintenance_petition"]
SCHEMA_FIELDS = {"status", "selected_category", "confidence", "petition_type", "jurisdiction", "language",
                 "legal_ground", "relief_sought", "matched_rules", "missing_information",
                 "clarification_questions", "reason"}


def test_example_1_contested_cruelty_divorce_in_tamil():
    out = classify("I need a contested divorce petition for cruelty under Section 13(1)(ia) in Tamil Nadu, in Tamil.",
                   CATEGORIES)
    assert (out.status, out.selected_category) == ("template_match", "divorce_contested_cruelty_13_1_ia_tamil")
    assert out.confidence == 0.98
    assert (out.jurisdiction, out.language, out.petition_type) == ("Tamil Nadu", "tamil", "divorce_contested_cruelty")
    assert (out.legal_ground, out.relief_sought) == ("cruelty", "divorce")
    assert out.missing_information == [] and out.clarification_questions == []


def test_example_2_a_bare_divorce_request_needs_clarification():
    out = classify("I need a divorce petition.", CATEGORIES)
    assert (out.status, out.selected_category, out.confidence) == ("needs_clarification", None, 0.45)
    assert (out.petition_type, out.jurisdiction, out.language, out.legal_ground) == ("divorce", None, None, None)
    assert out.relief_sought == "divorce"
    assert out.missing_information == ["jurisdiction", "language", "legal_ground", "contested_or_mutual_consent"]
    assert out.clarification_questions == [
        "Is this a contested divorce or mutual-consent divorce?", "Which state and court jurisdiction should be used?",
        "Should the petition be drafted in Tamil or English?", "What is the legal ground for divorce?"]


def test_example_3_a_maintenance_request_matches_with_missing_details():
    out = classify("Prepare a maintenance petition.", CATEGORIES)
    assert (out.status, out.selected_category, out.confidence) == ("template_match", "maintenance_petition", 0.90)
    assert (out.petition_type, out.relief_sought, out.legal_ground) == ("maintenance", "maintenance", None)
    assert out.missing_information == ["jurisdiction", "language"]
    assert out.clarification_questions == ["Which state and court jurisdiction should be used?",
                                           "Should the petition be drafted in Tamil or English?"]


def test_the_output_has_exactly_the_schema_fields():
    assert set(ClassifyResult.model_fields) == SCHEMA_FIELDS
    assert set(classify("Prepare a maintenance petition.", CATEGORIES).model_dump()) == SCHEMA_FIELDS


def test_tamil_nadu_is_a_place_not_a_language():
    out = classify("Prepare a maintenance petition in Tamil Nadu.", CATEGORIES)
    assert out.jurisdiction == "Tamil Nadu" and out.language is None and "language" in out.missing_information


def test_language_is_read_only_when_stated():
    assert classify("maintenance petition in English", CATEGORIES).language == "english"
    assert classify("maintenance petition in Tamil and English", CATEGORIES).language == "mixed"
    assert classify("maintenance petition", CATEGORIES).language is None


def test_two_states_mean_the_jurisdiction_is_not_clear():
    out = classify("maintenance petition for Tamil Nadu or Kerala", CATEGORIES)
    assert out.jurisdiction is None and "jurisdiction:ambiguous" in out.matched_rules


def test_a_request_without_a_petition_type_needs_clarification():
    out = classify("Please help me with a case in Tamil Nadu.", CATEGORIES)
    assert (out.status, out.confidence, out.petition_type) == ("needs_clarification", 0.10, None)
    assert "petition_type" in out.missing_information


def test_two_petition_types_in_one_request_are_ambiguous():
    out = classify("I need a divorce and a maintenance petition.", CATEGORIES)
    assert out.status == "needs_clarification" and out.selected_category is None and out.confidence < CONFIDENCE_FLOOR


def test_mutual_consent_divorce_is_a_different_type():
    out = classify("Mutual consent divorce petition under 13B in Tamil Nadu in Tamil", ["divorce_mutual_consent_tamil"])
    assert out.petition_type == "divorce_mutual_consent" and out.status == "template_match"


def test_mutual_consent_mixed_with_cruelty_is_a_conflict():
    out = classify("Mutual consent divorce on the ground of cruelty", CATEGORIES)
    assert out.status == "needs_clarification" and "contested_or_mutual_consent" in out.missing_information


def test_contested_divorce_without_a_ground_asks_for_the_ground():
    out = classify("I need a contested divorce petition in Tamil Nadu in Tamil", CATEGORIES)
    assert out.status == "needs_clarification" and out.missing_information == ["legal_ground"]


def test_no_matching_category_is_reported():
    assert classify("Prepare a maintenance petition.", []).status == "no_matching_template"
    assert classify("Prepare a bail petition.", CATEGORIES).status == "no_matching_template"
    assert classify("Prepare a maintenance petition.", None).selected_category is None


def test_a_category_in_another_language_is_not_chosen_on_weak_evidence():
    out = classify("contested divorce petition for cruelty in Tamil Nadu in English", CATEGORIES)
    assert out.status == "needs_clarification" and out.selected_category is None
    assert "category:language_differs" in out.matched_rules and out.confidence < CONFIDENCE_FLOOR


def test_two_categories_that_fit_need_a_choice():
    out = classify("Prepare a maintenance petition", ["maintenance_a", "maintenance_b"])
    assert out.status == "needs_clarification" and out.selected_category is None


@pytest.mark.parametrize("text", ["Prepare a maintenance petition.", "I need a divorce petition.",
                                  "contested divorce for cruelty Tamil Nadu Tamil", "bail petition", "hello"])
def test_a_match_is_never_below_the_confidence_floor(text):
    out = classify(text, CATEGORIES)
    assert out.status != "template_match" or out.confidence >= CONFIDENCE_FLOOR
    assert 0.0 <= out.confidence <= 1.0


def test_the_request_text_is_never_copied_into_the_answer():
    out = classify("Maintenance petition for SECRET-CLIENT-NAME-XYZ of 12 Main Street", CATEGORIES)
    assert "SECRET-CLIENT-NAME-XYZ" not in out.model_dump_json() and "Main Street" not in out.model_dump_json()


def test_it_never_returns_a_template_id():
    out = classify("Prepare a maintenance petition.", CATEGORIES).model_dump()
    assert not any("id" in key.split("_") for key in out)
