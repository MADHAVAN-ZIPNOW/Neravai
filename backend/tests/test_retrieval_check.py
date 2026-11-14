"""The search check: the questions it builds, and how it scores them."""
import random

from app.services.retrieval_check import evaluate, found_rank, keywords_of, make_probe, script_of

TEXT = ("The petitioner is a resident of Chennai and has filed this petition for the relief prayed for herein. "
        "The respondent failed to deliver possession of the property described in the schedule below. "
        "The agreement dated twelfth March was executed in the presence of two attesting witnesses at Cuddalore. "
        "Therefore the petitioner seeks the intervention of this Honourable Court.")
TABLE = ("| S.No | Name | Extent |\n| 78 | Murugesan | 4.50 |\n| 79 | Rajavel | 3.25 |\n| 80 | Kumar | 1.10 |")


def test_a_text_question_keeps_the_most_distinctive_words_of_one_sentence():
    probe = make_probe(7, TEXT, random.Random(1))
    assert probe["kind"] == "text" and probe["chunk_id"] == 7 and probe["script"] == "english"
    assert 3 <= len(probe["query"].split()) <= 8
    assert probe["marker"] in " ".join(TEXT.split())


def test_a_table_question_asks_for_a_row_by_its_first_cells_and_a_column_name():
    probe = make_probe(3, TABLE, random.Random(2))
    assert probe["kind"] == "table"
    assert probe["marker"].startswith("| 7") and any(h in probe["query"] for h in ("S.No", "Name", "Extent"))


def test_a_chunk_with_nothing_testable_gives_no_question():
    assert make_probe(1, "Too short.", random.Random(1)) is None


def test_the_answer_is_found_when_any_returned_chunk_contains_the_source_text():
    marker = "the agreement was executed at cuddalore"
    assert found_rank(marker, ["something else", f"A. {marker} B."]) == 2
    assert found_rank(marker, ["nothing here"]) is None


def test_scores_count_first_place_top_five_and_misses():
    result = evaluate([1, 1, 3, None])
    assert result == {"probes": 4, "hit_at_1": 0.5, "hit_at_5": 0.75, "mrr": round((1 + 1 + 1 / 3) / 4, 3)}
    assert evaluate([])["probes"] == 0


def test_script_is_told_apart():
    assert script_of("The petitioner is a resident") == "english"
    assert script_of("\u0bae\u0ba9\u0bc1\u0ba4\u0bbe\u0bb0\u0bb0\u0bcd \u0b9a\u0bc6\u0ba9\u0bcd\u0ba9\u0bc8\u0baf\u0bbf\u0bb2\u0bcd") == "tamil"
    assert "petitioner" in keywords_of("The petitioner is a resident of Chennai")
