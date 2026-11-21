"""Result fusion: normalising, RRF, selection, access, live-tag enforcement, empty and repeated input."""
import math
import random

import pytest

from app.search.access import AccessScope
from app.search.filters import SearchFilters
from app.search.result_fusion.models import RawResult
from app.search.result_fusion.service import FusionInputError, QueryVariation, ResultFusionService
from app.search.result_fusion.settings import FusionSettings
from tests.fusion_helpers import FakeRepository, LIVE, NOW, comparable, lists, make_chunk, service, words

K = 60


def texts(count):
    return [make_chunk(i, words(f"c{i}x"), document_id=i) for i in range(1, count + 1)]


def test_the_same_chunk_from_dense_and_bm25_is_one_result_with_both_contributions():
    outcome = service(texts(3)).fuse([lists("q1", dense=[2, 1], bm25=[1, 3])])
    assert outcome.total_input_results == 4 and outcome.total_unique_chunks == 3
    assert [r["chunk_id"] for r in outcome.results] == [1, 2, 3]
    first = outcome.results[0]
    assert first["rrf_score"] == pytest.approx(1 / (K + 2) + 1 / (K + 1))
    assert first["method_scores"] == pytest.approx({"bm25": 1 / (K + 1), "dense": 1 / (K + 2)})
    assert first["search_methods"] == ["bm25", "dense"] and first["query_ids"] == ["q1"]
    assert [(a["search_method"], a["rank"]) for a in first["appearances"]] == [("bm25", 1), ("dense", 2)]


def test_four_queries_and_six_methods_make_24_lists_that_are_all_counted():
    methods = ["dense", "bm25", "metadata_dense", "metadata_bm25", "colbert", "multivector"]
    variations = [lists(f"q{q}", **{m: [1, 2, 3] if (q + i) % 2 else [3, 2, 1] for i, m in enumerate(methods)})
                  for q in range(1, 5)]
    outcome = service(texts(3)).fuse(variations)
    assert outcome.total_input_results == 4 * 6 * 3
    by_id = {r["chunk_id"]: r for r in outcome.results}
    for result in outcome.results:
        assert len(result["appearances"]) == 24 and set(result["query_ids"]) == {"q1", "q2", "q3", "q4"}
        assert set(result["method_scores"]) == set(methods)
        assert result["rrf_score"] == pytest.approx(sum(result["method_scores"].values()))
    expected_chunk_2 = 24 * 1 / (K + 2)  # chunk 2 is rank 2 in every list
    assert by_id[2]["rrf_score"] == pytest.approx(expected_chunk_2)
    ranks_of_1 = [a["rank"] for a in by_id[1]["appearances"]]
    assert by_id[1]["rrf_score"] == pytest.approx(sum(1 / (K + r) for r in ranks_of_1))


def test_a_chunk_that_ranks_high_in_many_lists_beats_one_that_ranks_first_in_one():
    outcome = service(texts(3)).fuse([lists("q1", dense=[1, 2, 3]), lists("q2", bm25=[2, 3, 1]), lists("q3", colbert=[2, 1, 3])])
    assert [r["chunk_id"] for r in outcome.results] == [2, 1, 3]


def test_raw_scores_never_change_the_ranking():
    low = lists("q1", dense=[1, 2]).results
    high = [RawResult(r.query_id, r.search_method, r.rank, 9999.0 if r.rank == 2 else -5.0, NOW, chunk_id=r.chunk_id) for r in low]
    ordered = service(texts(2)).fuse([QueryVariation("q1", high)])
    assert [r["chunk_id"] for r in ordered.results] == [1, 2]


def test_a_chunk_twice_in_one_list_counts_once_at_its_best_rank_but_keeps_both_appearances():
    outcome = service(texts(2)).fuse([lists("q1", dense=[1, 2, 1])])
    chunk_one = next(r for r in outcome.results if r["chunk_id"] == 1)
    assert chunk_one["rrf_score"] == pytest.approx(1 / (K + 1)) and len(chunk_one["appearances"]) == 2


def test_top_k_selects_the_best_and_numbers_the_positions():
    outcome = service(texts(6)).fuse([lists("q1", dense=[6, 5, 4, 3, 2, 1])], top_k=3)
    assert [r["chunk_id"] for r in outcome.results] == [6, 5, 4] and [r["position"] for r in outcome.results] == [1, 2, 3]
    assert outcome.total_unique_chunks == 6 and len({r["trace_id"] for r in outcome.results}) == 1
    assert outcome.results[0]["trace_id"] == outcome.trace_id


def test_rrf_k_is_configurable():
    outcome = service(texts(1), FusionSettings(rrf_k=10)).fuse([lists("q1", dense=[1])])
    assert outcome.results[0]["rrf_score"] == pytest.approx(1 / 11)


def test_a_missing_content_hash_is_handled_and_empty_chunks_are_never_merged():
    chunks = [make_chunk(1, "some real text here", content_hash=None), make_chunk(2, "", content_hash=None),
              make_chunk(3, "   ", content_hash=None)]
    outcome = service(chunks).fuse([lists("q1", dense=[1, 2, 3])])
    assert [r["chunk_id"] for r in outcome.results] == [1, 2, 3] and outcome.duplicate_groups == []
    assert len(outcome.results[0]["content_hash"]) == 64 and outcome.results[1]["content_hash"] is None


def test_ids_are_canonicalised_and_a_vector_id_is_mapped_to_its_chunk():
    raw = [RawResult("q1", "dense", 1, None, NOW, chunk_id=" 0002 "), RawResult("q1", "bm25", 1, None, NOW, chunk_id="2"),
           RawResult("q1", "multivector", 1, None, NOW, vector_id=900), RawResult("q1", "multivector", 2, None, NOW, vector_id=901),
           RawResult("q1", "dense", 3, None, NOW, chunk_id="abc"), RawResult("q1", "dense", 4, None, NOW, chunk_id=True),
           RawResult("q1", "dense", 5, None, NOW), RawResult("q1", "dense", 6, None, NOW, chunk_id=999)]
    outcome = service(texts(3), vector_ids={900: 2}).fuse([QueryVariation("q1", raw)])
    two = next(r for r in outcome.results if r["chunk_id"] == 2)
    assert set(two["search_methods"]) == {"dense", "bm25", "multivector"}  # one chunk, three ways of naming it
    stats = outcome.stats
    assert (stats["invalid_ids"], stats["unresolved_vector_ids"], stats["not_available"]) == (3, 1, 1)


# ---- access and live version ----

def two_folders():
    return [make_chunk(1, words("a"), document_id=1), make_chunk(2, words("b"), document_id=2),
            make_chunk(3, words("c"), document_id=3, case_numbers=["WP 7/2024"])]


def test_chunks_outside_the_users_access_scope_never_reach_the_results_or_the_counts():
    scope = AccessScope(folders=("clients/doc1",), case_numbers=("WP 7/2024",))
    outcome = service(two_folders()).fuse([lists("q1", dense=[1, 2, 3])], filters=SearchFilters(access=scope))
    assert [r["chunk_id"] for r in outcome.results] == [1, 3]
    assert outcome.total_unique_chunks == 2 and outcome.stats["not_available"] == 1


def test_a_user_with_no_access_gets_nothing():
    outcome = service(two_folders()).fuse([lists("q1", dense=[1, 2, 3])], filters=SearchFilters(access=AccessScope()))
    assert outcome.results == [] and outcome.total_unique_chunks == 0


def test_the_final_check_removes_a_chunk_that_is_not_allowed_even_if_it_reached_fusion():
    scope = AccessScope(folders=("clients/doc1",))
    leaky = ResultFusionService(FakeRepository(two_folders(), leaky=True), FusionSettings())
    outcome = leaky.fuse([lists("q1", dense=[1, 2, 3])], filters=SearchFilters(access=scope))
    assert [r["chunk_id"] for r in outcome.results] == [1] and outcome.stats["blocked_at_final_check"] == 2


def test_staging_chunks_and_chunks_of_inactive_versions_are_never_returned():
    chunks = [make_chunk(1, words("a")), make_chunk(2, words("b"), tag=LIVE + "~staging7"),
              make_chunk(3, words("c"), status="PROCESSING"), make_chunk(4, words("d"), tag="old-model-v0")]
    for repository in (FakeRepository(chunks), FakeRepository(chunks, leaky=True)):  # hidden when loading, and again at the end
        outcome = ResultFusionService(repository, FusionSettings()).fuse([lists("q1", dense=[1, 2, 3, 4])])
        assert [r["chunk_id"] for r in outcome.results] == [1]
        assert all("~staging" not in r["embedding_model_version"] and r["embedding_model_version"] == LIVE for r in outcome.results)


# ---- empty and repeated input ----

@pytest.mark.parametrize("variations", [[], [lists("q1")], [lists("q1", dense=[]), lists("q2", bm25=[])]])
def test_empty_input_gives_an_empty_answer(variations):
    outcome = service(texts(2)).fuse(variations)
    assert outcome.results == [] and outcome.total_unique_chunks == 0 and outcome.total_input_results == 0
    assert outcome.duplicate_groups == [] and outcome.suppressed_duplicates == [] and outcome.trace_id


def test_unknown_chunks_alone_give_an_empty_answer():
    outcome = service(texts(1)).fuse([lists("q1", dense=[50, 51])])
    assert outcome.results == [] and outcome.total_input_results == 2 and outcome.stats["not_available"] == 2


def test_too_much_input_is_refused():
    with pytest.raises(FusionInputError):
        service(texts(1), FusionSettings(max_input_results=3)).fuse([lists("q1", dense=[1, 1, 1, 1])])


def test_the_same_input_gives_the_same_output_whatever_order_it_arrives_in():
    chunks = texts(8)
    variations = [lists("q1", dense=[3, 1, 2, 8], bm25=[2, 3, 5]), lists("q2", dense=[1, 3, 4], colbert=[7, 2, 1]),
                  lists("q3", metadata_bm25=[6, 1, 3], multivector=[3, 2, 6])]
    first = comparable(service(chunks).fuse(variations))
    assert first == comparable(service(chunks).fuse(variations))
    rng = random.Random(5)
    for _ in range(5):
        shuffled = [QueryVariation(v.query_id, rng.sample(list(v.results), len(v.results))) for v in variations]
        rng.shuffle(shuffled)
        assert comparable(service(chunks).fuse(shuffled)) == first


def test_ties_are_broken_the_same_way_every_time():
    outcome = service(texts(3)).fuse([lists("q1", dense=[3, 1, 2]), lists("q2", dense=[2, 3, 1]), lists("q3", dense=[1, 2, 3])])
    scores = [r["rrf_score"] for r in outcome.results]
    assert all(score == pytest.approx(scores[0]) for score in scores)
    assert [r["chunk_id"] for r in outcome.results] == [1, 2, 3]  # equal score, equal best rank: lowest chunk id first
    assert math.isclose(sum(scores), 3 * (1 / 61 + 1 / 62 + 1 / 63))
