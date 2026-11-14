from datetime import date

import pytest

from app.petition.services import case_facts as cf
from app.petition.services.field_values import InvalidValue, coerce_value
from tests.petition.assistant_helpers import complete_case_data, definition, facts

TODAY = date(2026, 11, 10)


def test_new_facts_are_added_to_the_old_ones():
    old = cf.merge_facts({}, facts(petitioner={"full_name": "Meena"}, jurisdiction="Tamil Nadu"))
    new = cf.merge_facts(old, facts(petitioner={"age": 40}, language="tamil"))
    assert new["petitioner"] == {"full_name": "Meena", "age": 40} and new["jurisdiction"] == "Tamil Nadu"
    assert new["language"] == "tamil"


def test_a_missing_value_never_erases_a_known_one():
    old = cf.merge_facts({}, facts(petitioner={"full_name": "Meena", "age": 40}, marriage={"date": "2010-03-15"}))
    new = cf.merge_facts(old, facts(petitioner={"full_name": None, "age": None}, marriage={"date": None},
                                    jurisdiction=None, grounds_facts_input=None))
    assert new["petitioner"] == {"full_name": "Meena", "age": 40} and new["marriage"]["date"] == "2010-03-15"


def test_a_new_non_empty_value_replaces_the_old_one():
    old = cf.merge_facts({}, facts(petitioner={"age": 40}))
    assert cf.merge_facts(old, facts(petitioner={"age": 41}))["petitioner"]["age"] == 41


def test_children_are_merged_by_name_and_not_duplicated():
    old = cf.merge_facts({}, facts(children=[{"name": "Arun"}]))
    new = cf.merge_facts(old, facts(children=[{"name": "arun", "date_of_birth": "2011-02-10", "gender": "male"},
                                              {"name": "Divya"}]))
    assert [c["name"] for c in new["children"]] == ["Arun", "Divya"] and new["children"][0]["date_of_birth"] == "2011-02-10"


def test_grounds_are_added_once_and_facts_text_is_appended():
    old = cf.merge_facts({}, facts(grounds=["cruelty"], grounds_facts_input="First fact."))
    new = cf.merge_facts(old, facts(grounds=["Cruelty", "desertion"], grounds_facts_input="Second fact."))
    assert new["grounds"] == ["cruelty", "desertion"] and new["grounds_facts_input"] == "First fact.\nSecond fact."
    assert cf.merge_facts(new, facts(grounds_facts_input="Second fact."))["grounds_facts_input"] == new["grounds_facts_input"]


def test_facts_are_mapped_to_template_field_names():
    fields = cf.effective_fields(complete_case_data())
    assert fields["petitioner_name"] == "Meena" and fields["marriage_date"] == "2010-03-15" and fields["has_children"] is True
    assert fields["court_city"] == "Example City"


def test_a_lawyer_edit_wins_over_the_extracted_fact():
    data = complete_case_data(petitioner_name="Meena K")
    assert cf.effective_fields(data)["petitioner_name"] == "Meena K"


# 12 missing required fields
def test_missing_required_fields_are_listed():
    missing = cf.missing_keys(definition().fields, {})
    assert {"court_city", "petitioner_name", "marriage_date", "documents", "has_children"} <= set(missing)
    assert "case_number" not in missing and "grounds_section" not in missing  # optional, and AI-drafted
    assert cf.missing_keys(definition().fields, cf.effective_fields(complete_case_data())) == []


def test_false_and_zero_are_real_answers_not_missing_values():
    values = cf.effective_fields(complete_case_data(court_fee_amount=0, has_dowry_details=False))
    assert "court_fee_amount" not in cf.missing_keys(definition().fields, values)
    assert "has_dowry_details" not in cf.missing_keys(definition().fields, values)


# 14, 15 dependencies
def test_dependent_fields_are_required_only_when_their_parent_is_true():
    values = cf.effective_fields(complete_case_data(has_dowry_details=True))
    assert "dowry_details" in cf.missing_keys(definition().fields, values)
    assert "dowry_details" not in cf.required_keys(definition().fields, cf.effective_fields(complete_case_data()))
    values = cf.effective_fields(complete_case_data(sensitive_allegations_approved=True))
    assert "sensitive_allegations_input" in cf.missing_keys(definition().fields, values)


def test_children_must_be_complete_when_the_parent_is_true():
    data = complete_case_data()
    data["facts"]["children"] = [{"name": "Arun"}]
    assert "children" in cf.missing_keys(definition().fields, cf.effective_fields(data))
    data["facts"]["children"] = [{"name": "Arun", "date_of_birth": "2011-02-10", "gender": "boy"}]
    assert "children" not in cf.missing_keys(definition().fields, cf.effective_fields(data))


def test_children_are_not_required_when_the_parent_is_false():
    values = cf.effective_fields(complete_case_data(has_children=False))
    assert "children" not in cf.required_keys(definition().fields, values)


# 13 date validation
@pytest.mark.parametrize("changes,expected", [
    ({}, []),
    ({"marriage_date": "2023-06-01"}, ["separation_date must be after marriage_date"]),
    ({"marriage_date": "2024-01-01"}, ["separation_date must be after marriage_date"]),
    ({"separation_date": "2027-01-01", "signing_date": "2026-12-01"}, ["separation_date must not be after signing_date"]),
    ({"signing_date": "2026-11-09"}, ["signing_date must be today or later"]),
    ({"marriage_date": "2026-11-10"}, ["marriage_date must be in the past", "separation_date must be after marriage_date"]),
    ({"marriage_date": "not-a-date"}, ["marriage_date is not a valid date"]),
])
def test_date_rules(changes, expected):
    values = {"marriage_date": "2010-03-15", "separation_date": "2023-06-01", "signing_date": "2026-12-15", **changes}
    assert cf.validate_dates(values, TODAY) == expected


def test_marriage_before_separation_before_signing_passes():
    assert cf.validate_dates({"marriage_date": "2010-03-15", "separation_date": "2023-06-01",
                              "signing_date": "2026-11-10"}, TODAY) == []


def test_a_child_cannot_be_born_before_the_marriage_or_in_the_future():
    values = {"marriage_date": "2010-03-15", "children": [{"date_of_birth": "2009-01-01"}, {"date_of_birth": "2030-01-01"},
                                                          {"date_of_birth": "2011-02-10"}]}
    problems = cf.validate_dates(values, TODAY)
    assert [p[:7] for p in problems] == ["child 1", "child 2"]


# edited values
def test_edited_values_are_checked_by_field_type():
    by_key = {d.key: d for d in definition().fields}
    assert coerce_value(by_key["court_fee_amount"], 50) == 50 and coerce_value(by_key["court_city"], "  Chennai ") == "Chennai"
    assert coerce_value(by_key["marriage_date"], "2010-03-15") == "2010-03-15" and coerce_value(by_key["court_city"], "") is None
    assert coerce_value(by_key["has_children"], False) is False
    for key, bad in (("marriage_date", "15/03/2010"), ("court_fee_amount", "fifty"), ("has_children", "yes"),
                     ("who_left_matrimonial_home", "someone"), ("documents", [{"document_name": "x"}]),
                     ("children", [{"name": "A", "date_of_birth": "2011-02-10", "gender": "robot"}])):
        with pytest.raises(InvalidValue):
            coerce_value(by_key[key], bad)
