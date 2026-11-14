"""The storage rating: how it is calculated, and that it never pretends."""
import pytest

from app.services.quality_scorecard import build_criteria, cap_for, grade_for, rate

CHECKS = {"passed": 100, "total": 100}
WEIGHTS = {"readable_text": 35, "pages_searchable": 25, "vectors_complete": 20, "checks_passed": 20}


def score(ok, suspect, garbled, pages=100, held=0, vectors=None, checks=CHECKS):
    chunks = {"ok": ok, "suspect": suspect, "garbled": garbled}
    vectors = ok + suspect + garbled if vectors is None else vectors
    criteria = [{**c, "weight": WEIGHTS[c["name"]]} for c in build_criteria(chunks, pages, held, vectors, checks)]
    total = ok + suspect + garbled
    return rate(criteria, garbled / total if total else 0.0)


def test_everything_clean_is_an_a():
    assert score(100, 0, 0) == {"score": 100.0, "grade": "A"}


def test_unreadable_text_caps_the_grade_however_good_the_rest_is():
    assert score(60, 0, 40) == {"score": 49.0, "grade": "F"}  # 40% unreadable: never a pass
    assert score(95, 0, 5)["score"] == 79.0 and score(95, 0, 5)["grade"] == "C"
    assert score(999, 0, 1)["score"] == 94.0 and score(999, 0, 1)["grade"] == "B"  # one bad chunk: never an A


def test_doubtful_text_counts_half():
    assert score(50, 50, 0)["score"] == pytest.approx(91.2, abs=0.1)


def test_pages_held_back_lower_the_score():
    assert score(100, 0, 0, pages=100, held=40)["score"] == pytest.approx(90.0)


def test_missing_vectors_lower_the_score():
    assert score(100, 0, 0, vectors=50)["score"] == pytest.approx(90.0)


def test_an_empty_database_has_no_grade_instead_of_a_fake_one():
    assert score(0, 0, 0, pages=0, vectors=0, checks={"passed": 0, "total": 0}) == {"score": None, "grade": "-"}


def test_grade_boundaries_and_caps():
    assert [grade_for(s) for s in (99, 90, 75, 55, 10)] == ["A", "B", "C", "D", "F"]
    assert cap_for(0) == 100.0 and cap_for(0.5) == 49.0
