"""Heading detection: real headings are found, sentence fragments are not."""
from app.pipeline.structure_rules import heading_kind


def test_real_headings_are_still_found():
    assert heading_kind("ORDER") == "ORDER"
    assert heading_kind("GROUNDS:") == "GROUNDS"
    assert heading_kind("Annexure P-1") == "ANNEXURE"
    assert heading_kind("PRAYER") == "PRAYER"
    assert heading_kind("1. Facts of the case") == "FACTS"
    assert heading_kind("AFFIDAVIT") == "AFFIDAVIT"


def test_a_sentence_continued_from_the_previous_page_is_not_a_heading():
    # the real text that was wrongly read as an ORDER heading
    fragment = "order passed by this Hon\u2019ble Court if the detenue is grant leave under the Tamil Nadu Suspension of Sentence Rules, 1982."
    assert heading_kind(fragment) is None
    assert heading_kind("grounds on which the petitioner relies are as follows") is None


def test_a_long_line_that_merely_starts_with_a_heading_word_is_prose():
    assert heading_kind("Order of the Hon'ble Court dated 12.03.2023 was passed in the presence of both the parties herein") is None


def test_tamil_headings_still_work():
    assert heading_kind("\u0b89\u0ba4\u0bcd\u0ba4\u0bb0\u0bb5\u0bc1") == "ORDER"
