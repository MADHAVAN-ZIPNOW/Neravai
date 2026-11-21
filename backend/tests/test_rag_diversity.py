"""Diversity: the per-document cap, per-type rules and the final evidence limit. Land records are never excluded, only limited."""
import random

import pytest

from app.rag.models import Candidate, DroppedCandidate, RagContext, RagRequest, UserScope
from app.rag.pipeline import StageRunner
from app.rag.retrieval.diversity import DocumentDiversityStage, apply_document_cap, apply_type_weights, select_evidence
from app.rag.settings import RagSettings


def cand(chunk_id, document_id, score, document_type=None, raw=None):
    return Candidate(chunk_id=chunk_id, document_id=document_id, document_version_id=document_id * 10, page_start=1, page_end=1, content="x",
                     score=score if raw is None else raw, adjusted_score=score, document_type=document_type)


def ids(selection):
    return [c.chunk_id for c in selection.kept]


def flood():
    """10 land-record documents with 5 strong chunks each, and 3 petition documents with 4 weaker chunks each."""
    land = [cand(1000 + d * 10 + n, d, 0.050 - 0.0001 * (d * 5 + n), "land_record") for d in range(1, 11) for n in range(5)]
    petitions = [cand(2000 + d * 10 + n, 100 + d, 0.020 - 0.0001 * (d * 4 + n), "petition") for d in range(1, 4) for n in range(4)]
    return land + petitions


# ---- the per-document cap ----

def test_a_document_keeps_its_three_best_chunks_and_the_rest_are_dropped_with_a_reason():
    chunks = [cand(i, 1, 0.05 - i * 0.001) for i in range(1, 6)] + [cand(10, 2, 0.001)]
    selection = apply_document_cap(chunks, RagSettings())
    assert ids(selection) == [1, 2, 3, 10]
    assert [(d.chunk_id, d.document_id, d.reason) for d in selection.dropped] == [(4, 1, "document_cap"), (5, 1, "document_cap")]


def test_the_best_chunk_of_every_document_always_survives_even_a_strict_cap():
    chunks = [cand(d * 10 + n, d, 0.05 - d * 0.001 - n * 0.0001) for d in range(1, 8) for n in range(4)]
    selection = apply_document_cap(chunks, RagSettings(max_chunks_per_document=1))
    assert sorted(ids(selection)) == [d * 10 for d in range(1, 8)] and len(selection.dropped) == 21


def test_a_per_type_cap_overrides_the_general_cap():
    chunks = [cand(n, 1, 0.05 - n * 0.001, "land_record") for n in range(5)] + [cand(10 + n, 2, 0.04 - n * 0.001, "petition") for n in range(5)]
    selection = apply_document_cap(chunks, RagSettings(document_type_caps={"land_record": 1}))
    assert ids(selection) == [0, 10, 11, 12]


def test_the_cap_orders_by_adjusted_score_then_raw_score_then_chunk_id():
    chunks = [cand(5, 1, 0.03, raw=0.01), cand(4, 1, 0.03, raw=0.02), cand(3, 1, 0.03, raw=0.02), cand(2, 1, 0.01, raw=0.09)]
    assert ids(apply_document_cap(chunks, RagSettings(max_chunks_per_document=4))) == [3, 4, 5, 2]


def test_nothing_is_dropped_when_each_document_is_within_the_cap():
    chunks = [cand(1, 1, 0.03), cand(2, 1, 0.02), cand(3, 2, 0.01)]
    selection = apply_document_cap(chunks, RagSettings())
    assert ids(selection) == [1, 2, 3] and selection.dropped == () and apply_document_cap([], RagSettings()).kept == ()


# ---- type weights ----

def test_without_weights_the_scores_are_untouched():
    chunks = [cand(1, 1, 0.03, "land_record"), cand(2, 2, 0.02, "petition")]
    weighted = apply_type_weights(chunks, RagSettings())
    assert [c.adjusted_score for c in weighted] == [0.03, 0.02]


def test_a_type_weight_moves_scores_and_the_cap_then_works_on_the_new_order():
    chunks = [cand(1, 1, 0.030, "land_record"), cand(2, 2, 0.020, "petition")]
    weighted = apply_type_weights(chunks, RagSettings(document_type_weights={"land_record": 0.5, "petition": 1.0}))
    assert [c.chunk_id for c in weighted] == [2, 1] and weighted[1].adjusted_score == pytest.approx(0.015)
    assert chunks[0].adjusted_score == 0.030  # the originals are untouched
    boosted = apply_type_weights(chunks, RagSettings(document_type_weights={"land_record": 2.0}))
    assert [c.chunk_id for c in boosted] == [1, 2]


# ---- the final evidence ----

def test_the_global_cap_limits_the_final_evidence_and_says_why():
    chunks = [cand(i, i, 0.05 - i * 0.001) for i in range(1, 12)]
    selection = select_evidence(chunks, RagSettings(evidence_max_chunks=8))
    assert ids(selection) == list(range(1, 9)) and {d.reason for d in selection.dropped} == {"evidence_limit"} and len(selection.dropped) == 3


def test_a_per_type_maximum_limits_one_kind_of_source_in_the_evidence():
    chunks = [cand(i, i, 0.06 - i * 0.001, "land_record") for i in range(1, 6)] + [cand(10 + i, 20 + i, 0.02 - i * 0.001, "petition") for i in range(1, 6)]
    selection = select_evidence(chunks, RagSettings(evidence_max_chunks=6, document_type_max_chunks={"land_record": 2}))
    assert ids(selection) == [1, 2, 11, 12, 13, 14]
    assert [d.reason for d in selection.dropped if d.chunk_id <= 5] == ["type_cap"] * 3


def test_land_records_flood_the_evidence_unless_the_type_rules_are_set_and_are_never_excluded():
    pool = apply_document_cap(flood(), RagSettings()).kept
    assert len(pool) == 30 + 9  # 10 land documents x 3 chunks, 3 petition documents x 3 chunks: the cap alone is not enough to stop a flood
    neutral = select_evidence(pool, RagSettings())
    assert {c.document_type for c in neutral.kept} == {"land_record"}  # relevance decides by default, until evaluation says otherwise
    limited = select_evidence(pool, RagSettings(document_type_max_chunks={"land_record": 3}))
    kinds = [c.document_type for c in limited.kept]
    assert kinds.count("land_record") == 3 and kinds.count("petition") == 5 and len(kinds) == 8
    assert limited.kept[0].document_type == "land_record" and limited.kept[0].chunk_id == max(pool, key=lambda c: c.adjusted_score).chunk_id
    assert [d.reason for d in limited.dropped].count("type_cap") == 27  # land-record chunks held back, not removed from the corpus or the pool


def test_a_land_record_question_can_still_have_land_records_as_its_evidence():
    land_only = [cand(i, i, 0.05 - i * 0.001, "land_record") for i in range(1, 7)]
    assert len(select_evidence(land_only, RagSettings()).kept) == 6  # no type limit set: all six stay
    assert len(select_evidence(land_only, RagSettings(document_type_max_chunks={"land_record": 4})).kept) == 4  # a limit would apply if configured


def test_chunks_without_a_document_type_are_treated_as_one_kind_with_no_special_limit():
    chunks = [cand(i, i, 0.05 - i * 0.001) for i in range(1, 5)]
    assert ids(select_evidence(chunks, RagSettings(document_type_max_chunks={"land_record": 1}))) == [1, 2, 3, 4]


def test_the_result_does_not_depend_on_the_order_of_the_input():
    pool = flood()
    settings = RagSettings(document_type_max_chunks={"land_record": 3})
    first = ids(select_evidence(apply_document_cap(pool, settings).kept, settings))
    for seed in range(5):
        shuffled = pool[:]
        random.Random(seed).shuffle(shuffled)
        assert ids(select_evidence(apply_document_cap(shuffled, settings).kept, settings)) == first


# ---- the pipeline stage ----

def context(candidates):
    return RagContext(request=RagRequest(question="a question"), scope=UserScope(username="asha", role="viewer"), candidates=tuple(candidates))


def test_the_stage_caps_the_candidates_and_records_what_it_dropped():
    settings = RagSettings()
    stage = DocumentDiversityStage(settings)
    assert stage.enabled(settings) and stage.required is False and stage.name == "diversity"
    result = StageRunner([stage], settings).run(context(flood()))
    assert len(result.candidates) == 39 and len(result.dropped) == 50 + 12 - 39
    assert {d.reason for d in result.dropped} == {"document_cap"}
    assert result.trace[0].counts["candidates"] == 39 and result.trace[0].counts["dropped"] == 23


def test_the_stage_adds_to_earlier_drops_and_keeps_the_pool_sorted_best_first():
    settings = RagSettings(max_chunks_per_document=1)
    chunks = [cand(1, 1, 0.01), cand(2, 1, 0.05), cand(3, 2, 0.03)]
    before = context(chunks).but(dropped=(DroppedCandidate(chunk_id=99, document_id=9, reason="evidence_limit"),))
    result = DocumentDiversityStage(settings).run(before)
    assert [c.chunk_id for c in result.candidates] == [2, 3] and [d.chunk_id for d in result.dropped] == [99, 1]


def test_the_stage_leaves_an_empty_pool_alone():
    result = DocumentDiversityStage(RagSettings()).run(context([]))
    assert result.candidates == () and result.dropped == ()
