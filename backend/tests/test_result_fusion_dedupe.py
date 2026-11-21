"""Result fusion: exact and near-duplicate handling, and the text helpers behind it."""
import pytest

from app.search.result_fusion.settings import FusionSettings
from app.search.result_fusion.text import containment, content_fingerprint, jaccard, normalize_text, numbers_of, shingles
from app.search.result_fusion.service import ResultFusionService
from tests.fusion_helpers import FakeRepository, alpha_words, lists, make_chunk

BASE = alpha_words("kk", 150)  # long enough that one changed word leaves the overlap above 0.95


def fuse(chunks, variations, settings=None, near=None, vectors=None, top_k=20):
    return ResultFusionService(FakeRepository(chunks, vectors=vectors), settings or FusionSettings()).fuse(
        variations, top_k, None, near)


def ids(outcome):
    return [r["chunk_id"] for r in outcome.results]


# ---- text helpers ----

def test_normalising_text_changes_only_what_cannot_matter():
    assert normalize_text("  Hello​   WORLD\n\tAgain﻿ ") == "hello world again"
    assert normalize_text("ＡＢＣ １２３") == "abc 123"  # NFKC: full-width forms
    tamil = "மனுதாரர்   கணவர்‌ மீது"
    assert normalize_text(tamil) == "மனுதாரர் கணவர் மீது"  # Tamil has no case; only spaces and zero-width marks go
    assert normalize_text("Straße İstanbul") == "straße İstanbul"  # only ASCII letters are lowercased
    assert normalize_text(None) == "" and normalize_text("   ") == ""


def test_the_fingerprint_is_the_same_for_texts_that_differ_only_in_format_and_none_for_nothing():
    a = "The Petitioner   seeks relief.\n"
    b = "﻿the petitioner seeks​ relief."
    assert content_fingerprint(a) == content_fingerprint(b) and len(content_fingerprint(a)) == 64
    assert content_fingerprint(a) != content_fingerprint("The petitioner seeks other relief.")
    assert content_fingerprint("") is None and content_fingerprint(" ​ ") is None


def test_overlap_measures():
    a, b = shingles("one two three four five", 3), shingles("two three four five six", 3)
    assert jaccard(a, b) == pytest.approx(2 / 4) and containment(a, b) == pytest.approx(2 / 3)
    assert shingles("only two", 3) == frozenset({"only", "two"}) and jaccard(frozenset(), a) == 0.0
    assert shingles("Court, fee. refund!", 2) == shingles("court fee refund", 2)  # ASCII punctuation is ignored
    assert numbers_of("Rs. 5,000 on 12.03.2023") == ["000", "03", "12", "2023", "5"]
    assert numbers_of("sale of 5 acres for 100") == ["100", "5"] and numbers_of("௧௨ ஏக்கர்") == ["௧௨"]  # Tamil digits count too


# ---- exact duplicates ----

def formatted_copy(text):
    return "﻿ " + text.replace(" ", "  \n").upper() + " ​"


def test_same_content_with_different_chunk_ids_is_one_result_and_the_copies_are_recorded():
    chunks = [make_chunk(1, BASE, document_id=1), make_chunk(2, formatted_copy(BASE), document_id=2),
              make_chunk(3, alpha_words("zz", 80), document_id=3)]
    outcome = fuse(chunks, [lists("q1", dense=[1, 2, 3], bm25=[2, 1])])
    assert len(outcome.results) == 2 and outcome.total_unique_chunks == 3
    group = outcome.duplicate_groups[0]
    assert group["reason"] == "exact_content" and len(group["normalized_content_hash"]) == 64
    assert {group["representative_chunk_id"], *group["duplicate_chunk_ids"]} == {1, 2}
    assert group["duplicates"][0]["document_id"] in (1, 2)
    representative = next(r for r in outcome.results if r["chunk_id"] == group["representative_chunk_id"])
    assert representative["duplicate_chunk_ids"] == group["duplicate_chunk_ids"]
    assert outcome.stats["exact_duplicates_removed"] == 1


def test_the_representative_is_the_copy_with_the_most_rrf_potential():
    chunks = [make_chunk(1, BASE), make_chunk(2, BASE, document_id=2)]
    outcome = fuse(chunks, [lists("q1", dense=[9, 8, 7, 6, 1]), lists("q2", dense=[2])])  # chunk 2 is first in q2
    assert ids(outcome) == [2] and outcome.duplicate_groups[0]["duplicate_chunk_ids"] == [1]


def test_equal_potential_goes_to_the_newer_version_then_to_the_lower_chunk_id():
    old, new = make_chunk(5, BASE, document_id=1, age_days=30), make_chunk(6, BASE, document_id=2, age_days=1)
    outcome = fuse([old, new], [lists("q1", dense=[5]), lists("q2", dense=[6])])
    assert ids(outcome) == [6]
    same_age = fuse([make_chunk(8, BASE, document_id=1), make_chunk(7, BASE, document_id=2)],
                    [lists("q1", dense=[8]), lists("q2", dense=[7])])
    assert ids(same_age) == [7]


def test_a_copys_appearances_are_not_added_to_the_representatives_score():
    chunks = [make_chunk(1, BASE), make_chunk(2, BASE, document_id=2)]
    outcome = fuse(chunks, [lists("q1", dense=[1], bm25=[2], colbert=[2], multivector=[2])])
    assert ids(outcome) == [2]
    assert outcome.results[0]["rrf_score"] == pytest.approx(3 / 61)  # its own three lists, not chunk 1's


def test_identical_text_in_different_documents_can_be_kept_apart_by_setting():
    chunks = [make_chunk(1, BASE, document_id=1), make_chunk(2, BASE, document_id=2)]
    variations = [lists("q1", dense=[1, 2])]
    assert len(fuse(chunks, variations).results) == 1
    assert ids(fuse(chunks, variations, FusionSettings(exact_dedup_scope="same_document"))) == [1, 2]
    same_doc = [make_chunk(1, BASE, document_id=1), make_chunk(2, BASE, document_id=1)]
    assert len(fuse(same_doc, variations, FusionSettings(exact_dedup_scope="same_document")).results) == 1


# ---- near duplicates ----

def one_word_changed(text):
    words_ = text.split(" ")
    words_[60] = "replaced"
    return " ".join(words_)


def test_text_that_is_almost_the_same_is_suppressed_and_the_higher_ranked_chunk_is_kept():
    chunks = [make_chunk(1, BASE, document_id=1), make_chunk(2, one_word_changed(BASE), document_id=2)]
    outcome = fuse(chunks, [lists("q1", dense=[1, 2])])
    assert ids(outcome) == [1]
    record = outcome.suppressed_duplicates[0]
    assert record["chunk_id"] == 2 and record["kept_chunk_id"] == 1 and record["reason"] == "near_duplicate_text"
    assert record["text_overlap"] >= 0.95 and outcome.results[0]["suppressed_duplicates"] == [record]
    assert outcome.stats["near_duplicates_suppressed"] == 1


def test_a_very_similar_embedding_suppresses_even_when_the_wording_differs():
    chunks = [make_chunk(1, alpha_words("aa", 60), document_id=1), make_chunk(2, alpha_words("bb", 60), document_id=2)]
    close = {1: [1.0, 0.0], 2: [0.98, 0.199]}  # cosine ~0.98
    outcome = fuse(chunks, [lists("q1", dense=[1, 2])], vectors=close)
    assert ids(outcome) == [1] and outcome.suppressed_duplicates[0]["reason"] == "near_duplicate_embedding"
    assert outcome.suppressed_duplicates[0]["cosine_similarity"] >= 0.97


def test_chunks_on_the_same_topic_are_all_kept():
    chunks = [make_chunk(1, alpha_words("aa", 60), document_id=1), make_chunk(2, alpha_words("bb", 60), document_id=2)]
    outcome = fuse(chunks, [lists("q1", dense=[1, 2])], vectors={1: [1.0, 0.0], 2: [0.9, 0.436]})  # cosine ~0.90
    assert ids(outcome) == [1, 2] and outcome.suppressed_duplicates == []


def test_chunks_whose_numbers_differ_are_never_near_duplicates():
    a, b = BASE + " paid rupees 5000", BASE + " paid rupees 50000"
    chunks = [make_chunk(1, a, document_id=1), make_chunk(2, b, document_id=2)]
    assert ids(fuse(chunks, [lists("q1", dense=[1, 2])])) == [1, 2]
    relaxed = fuse(chunks, [lists("q1", dense=[1, 2])], FusionSettings(number_guard=False))
    assert ids(relaxed) == [1]  # without the guard the same pair would have been merged


def test_chunks_of_two_different_known_cases_are_never_near_duplicates():
    different = [make_chunk(1, BASE, document_id=1, case_numbers=["WP 1/2024"]),
                 make_chunk(2, one_word_changed(BASE), document_id=2, case_numbers=["WP 2/2024"])]
    assert ids(fuse(different, [lists("q1", dense=[1, 2])])) == [1, 2]
    same = [make_chunk(1, BASE, document_id=1, case_numbers=["WP 1/2024"]),
            make_chunk(2, one_word_changed(BASE), document_id=2, case_numbers=["WP 1/2024"])]
    assert ids(fuse(same, [lists("q1", dense=[1, 2])])) == [1]


def test_a_lower_chunk_fully_inside_a_higher_one_on_overlapping_pages_is_an_overlapping_chunk():
    inside, extra = alpha_words("pp", 120), alpha_words("qq", 60)
    chunks = [make_chunk(1, inside + " " + extra, document_id=1, pages=(2, 3)), make_chunk(2, inside, document_id=1, pages=(3, 3))]
    outcome = fuse(chunks, [lists("q1", dense=[1, 2])])
    assert ids(outcome) == [1] and outcome.suppressed_duplicates[0]["reason"] == "overlapping_chunk"


def test_overlap_that_loses_something_the_lower_chunk_says_is_kept():
    inside, extra = alpha_words("pp", 120), alpha_words("qq", 60)
    chunks = [make_chunk(1, inside, document_id=1, pages=(3, 3)), make_chunk(2, inside + " " + extra, document_id=1, pages=(2, 3))]
    assert ids(fuse(chunks, [lists("q1", dense=[1, 2])])) == [1, 2]  # the lower chunk has 60 words the higher one lacks


def test_overlap_needs_the_same_document_and_overlapping_pages():
    inside, extra = alpha_words("pp", 120), alpha_words("qq", 60)
    longer = inside + " " + extra
    other_document = [make_chunk(1, longer, document_id=1, pages=(2, 3)), make_chunk(2, inside, document_id=2, pages=(3, 3))]
    other_pages = [make_chunk(1, longer, document_id=1, pages=(2, 3)), make_chunk(2, inside, document_id=1, pages=(7, 7))]
    for chunks in (other_document, other_pages):
        assert ids(fuse(chunks, [lists("q1", dense=[1, 2])])) == [1, 2]


def test_near_duplicate_suppression_can_be_switched_off_by_setting_or_request():
    chunks = [make_chunk(1, BASE, document_id=1), make_chunk(2, one_word_changed(BASE), document_id=2)]
    variations = [lists("q1", dense=[1, 2])]
    assert ids(fuse(chunks, variations, FusionSettings(near_dup_enabled=False))) == [1, 2]
    assert ids(fuse(chunks, variations, near=False)) == [1, 2]
    assert ids(fuse(chunks, variations, FusionSettings(near_dup_enabled=False), near=True)) == [1, 2]  # a request cannot override
    assert ids(fuse(chunks, variations, near=True)) == [1]
    repository = FakeRepository(chunks)
    ResultFusionService(repository, FusionSettings(near_dup_enabled=False)).fuse(variations)
    assert repository.calls["load_embeddings"] == 0


def test_thresholds_are_configurable():
    chunks = [make_chunk(1, alpha_words("aa", 60), document_id=1), make_chunk(2, alpha_words("bb", 60), document_id=2)]
    vectors = {1: [1.0, 0.0], 2: [0.9, 0.436]}
    loose = FusionSettings(cosine_threshold=0.85)
    assert ids(fuse(chunks, [lists("q1", dense=[1, 2])], loose, vectors=vectors)) == [1]


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("FUSION_RRF_K", "20")
    monkeypatch.setenv("FUSION_NEAR_DUP_ENABLED", "false")
    monkeypatch.setenv("FUSION_NEAR_DUP_COSINE", "0.9")
    monkeypatch.setenv("FUSION_EXACT_DEDUP_SCOPE", "same_document")
    loaded = FusionSettings.from_env()
    assert (loaded.rrf_k, loaded.near_dup_enabled, loaded.cosine_threshold, loaded.exact_dedup_scope) == (20, False, 0.9, "same_document")
    monkeypatch.setenv("FUSION_EXACT_DEDUP_SCOPE", "nonsense")
    assert FusionSettings.from_env().exact_dedup_scope == "any"


def test_a_long_run_of_distinct_chunks_loses_nothing():
    chunks = [make_chunk(i, alpha_words(f"s{chr(97 + i // 26)}{chr(97 + i % 26)}", 50) + f" item{i}", document_id=i)
              for i in range(1, 31)]
    outcome = fuse(chunks, [lists("q1", dense=list(range(1, 31)))], top_k=30)
    assert len(outcome.results) == 30 and outcome.duplicate_groups == [] and outcome.suppressed_duplicates == []
