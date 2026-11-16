"""Which petitions of a batch are compared with each other, and two small clean-ups found by the first batch run."""
from app.petition.builder.assemble import SAME_PLACEHOLDER_TWICE, assemble
from app.petition.builder.facts import collect
from app.petition.builder.model import Para, Segment
from app.petition.builder.registry import Registry
from app.petition.services.batch_service import group_for_comparison

KIND = {"identity": {"petition_type": "divorce_contested_cruelty", "language": "english"}}


def test_a_copy_of_another_petitions_text_is_not_pooled_and_neither_is_an_unknown_kind():
    repeated = {**KIND, "flags": [{"code": "duplicate_text"}]}
    unknown = {"identity": {"petition_type": "other_petition", "language": "english"}}
    groups = group_for_comparison([(1, KIND, ["a"]), (2, KIND, ["a"]), (3, repeated, ["a"]), (4, unknown, ["a"]), (5, KIND, [])])
    assert groups == {("divorce_contested_cruelty", "english"): [(1, ["a"]), (2, ["a"])]}


def test_petitions_are_grouped_by_kind_and_language():
    tamil = {"identity": {"petition_type": "divorce_contested_cruelty", "language": "tamil"}}
    assert set(group_for_comparison([(1, KIND, ["a"]), (2, tamil, ["a"])])) == {
        ("divorce_contested_cruelty", "english"), ("divorce_contested_cruelty", "tamil")}


def test_a_marriage_place_is_found_after_a_date_written_with_dots():
    registry = Registry()
    segment = Segment("clause_1", "clause", [Para("1. The marriage was solemnized on 12.08.2019 at Raja Mahal, Mettur according to Hindu rites.")])
    sections, _flags, _separate = assemble([segment], collect([segment], registry), registry, None)
    text = " ".join(s.text for s in sections)
    assert "Raja Mahal" not in text and "Mettur" not in text


def test_a_two_word_name_replaced_word_by_word_shows_one_placeholder():
    assert SAME_PLACEHOLDER_TWICE.sub(r"\1", "I, {{petitioner_name}} {{petitioner_name}}, verify") == "I, {{petitioner_name}}, verify"
    assert SAME_PLACEHOLDER_TWICE.sub(r"\1", "{{a}} and {{a}}") == "{{a}} and {{a}}"
