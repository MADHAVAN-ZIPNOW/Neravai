"""Retrieval metrics, checked against numbers worked out by hand."""
import math

import pytest

from app.rag.eval import metrics as m
from app.rag.eval.settings import EvalSettings

RANKED = [5, 3, 9, 1, 7, 2]
RELEVANT = {3: 2, 7: 1, 8: 2}  # chunk 8 is never retrieved


def test_recall_and_precision_count_relevant_chunks_in_the_top_k():
    assert m.recall_at_k(RANKED, RELEVANT, 5) == pytest.approx(2 / 3)
    assert m.recall_at_k(RANKED, RELEVANT, 1) == 0.0
    assert m.recall_at_k(RANKED, RELEVANT, 10) == pytest.approx(2 / 3)  # a short list is not padded
    assert m.precision_at_k(RANKED, RELEVANT, 5) == pytest.approx(0.4)
    assert m.precision_at_k(RANKED, RELEVANT, 10) == pytest.approx(0.2)  # the denominator is k, not the list length
    assert m.recall_at_k(RANKED, {}, 5) == 0.0


def test_mrr_is_one_over_the_first_relevant_rank_and_hit_rate_is_any_relevant():
    assert m.reciprocal_rank(RANKED, RELEVANT) == 0.5
    assert m.reciprocal_rank([1, 2, 4], RELEVANT) == 0.0
    assert m.hit_rate_at_k(RANKED, RELEVANT, 2) == 1.0 and m.hit_rate_at_k(RANKED, RELEVANT, 1) == 0.0


def test_graded_ndcg_matches_the_hand_calculation():
    dcg = (2 ** 2 - 1) / math.log2(3) + (2 ** 1 - 1) / math.log2(6)  # grade 2 at rank 2, grade 1 at rank 5
    ideal = 3 / math.log2(2) + 3 / math.log2(3) + 1 / math.log2(4)  # the best order is 2, 2, 1
    assert m.ndcg_at_k(RANKED, RELEVANT, 10) == pytest.approx(dcg / ideal)
    assert m.ndcg_at_k([3], {3: 2}, 10) == pytest.approx(1.0)
    assert m.ndcg_at_k([9, 9], {3: 2}, 10) == 0.0 and m.ndcg_at_k([3], {}, 10) == 0.0


def test_a_grade_two_chunk_counts_more_than_a_grade_one_chunk():
    assert m.ndcg_at_k([1, 2], {1: 2, 2: 1}, 10) > m.ndcg_at_k([2, 1], {1: 2, 2: 1}, 10)


def test_page_coverage_is_the_share_of_required_pages_touched():
    required = {("d", 1), ("d", 2), ("e", 5)}
    assert m.page_coverage(required, [("d", 1, 2)]) == pytest.approx(2 / 3)
    assert m.page_coverage(required, [("d", 1, 2), ("e", 4, 6)]) == 1.0
    assert m.page_coverage(required, [("x", 1, 9)]) == 0.0
    assert m.page_coverage([], [("d", 1, 2)]) is None  # nothing required: not applicable


def test_entity_coverage_ignores_case_spacing_and_zero_width_marks():
    texts = ["Petition  WP 1/2024 ​filed by RAJAN"]
    assert m.entity_coverage(["wp 1/2024", "Rajan"], texts) == 1.0
    assert m.entity_coverage(["WP 1/2024", "Kumar"], texts) == 0.5
    assert m.entity_coverage([], texts) is None


def test_duplicate_rates_separate_exact_from_near_copies():
    base = " ".join(f"word{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(150))
    changed = base.replace("worda", "wordz", 1)
    texts = [base, "  " + base.upper() + " ", changed, "something entirely different here today"]
    rates = m.duplicate_rates(texts)
    assert rates == {"exact": 0.25, "near": 0.25}
    assert m.duplicate_rates([]) == {"exact": 0.0, "near": 0.0}


def test_percentiles_interpolate():
    assert m.percentile([1, 2, 3, 4], 50) == 2.5
    assert m.percentile([1, 2, 3, 4], 95) == pytest.approx(3.85)
    assert m.percentile([7], 95) == 7 and m.percentile([], 50) == 0.0


def test_the_bootstrap_interval_is_repeatable_and_contains_the_mean():
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.5, 0.75]
    first, second = m.mean_with_interval(values, EvalSettings()), m.mean_with_interval(values, EvalSettings())
    assert first == second and first["n"] == 8
    assert first["ci_low"] <= first["mean"] <= first["ci_high"]
    assert m.mean_with_interval([], EvalSettings())["n"] == 0
    single = m.mean_with_interval([0.4], EvalSettings())
    assert single["ci_low"] == single["ci_high"] == 0.4


def test_more_data_gives_a_narrower_interval():
    few = m.mean_with_interval([1.0, 0.0] * 3, EvalSettings())
    many = m.mean_with_interval([1.0, 0.0] * 60, EvalSettings())
    assert (many["ci_high"] - many["ci_low"]) < (few["ci_high"] - few["ci_low"])


def test_a_paired_difference_is_the_mean_of_the_per_question_changes():
    diff = m.paired_difference([0.5, 0.5, 1.0], [1.0, 1.0, 1.0], EvalSettings())
    assert diff["mean"] == pytest.approx(1 / 3) and diff["n"] == 3 and diff["ci_low"] >= 0


def test_question_metrics_has_every_headline_number():
    scores = m.question_metrics(RANKED, RELEVANT, 20)
    assert set(scores) == {"recall@5", "recall@10", "recall@20", "precision@5", "precision@10", "mrr", "ndcg@10", "hit_rate@10"}
    assert scores["mrr"] == 0.5 and scores["recall@5"] == pytest.approx(2 / 3)
