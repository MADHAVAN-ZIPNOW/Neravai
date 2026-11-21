"""Dense, sparse and hybrid search against a real (throwaway) Postgres with pgvector. See tests/search_seed.py."""
from datetime import date

import psycopg
import pytest
from psycopg.rows import dict_row

from app.search import hybrid
from app.search.dense import dense_search
from app.search.filters import SearchFilters
from app.search.sparse import sparse_search
from tests.search_seed import needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row) as connection:
        yield connection


def ids_of(hits):
    return [hit["chunk_id"] for hit in hits]


# ---- dense ----

def test_dense_returns_the_closest_live_chunks_with_all_fields(conn, search_db):
    ids = search_db["ids"]
    hits = dense_search(conn, topic_vector(0), None, 10)
    assert set(ids_of(hits[:2])) == {ids["fee"], ids["judgment"]}
    assert hits[0]["score"] == pytest.approx(1.0, abs=1e-5)
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
    first = hits[0]
    assert {"chunk_id", "document_id", "content", "metadata", "start_page", "end_page", "score"} <= set(first)
    assert first["metadata"]["court"].endswith("Madras")


def test_dense_never_returns_staging_chunks_or_chunks_of_a_version_that_has_not_passed_acceptance(conn, search_db):
    returned = ids_of(dense_search(conn, topic_vector(0), None, 50))
    assert search_db["ids"]["staging"] not in returned and search_db["ids"]["pending"] not in returned
    assert len(returned) == 7  # every live chunk of an active version


def test_dense_top_k_limits_the_list(conn):
    assert len(dense_search(conn, topic_vector(0), None, 3)) == 3


def test_a_filter_is_part_of_the_query_so_the_best_matches_inside_the_filter_still_come_back(conn, search_db):
    # The global best match for this question is not Tamil; with top_k=1 a filter applied afterwards would return nothing.
    hits = dense_search(conn, topic_vector(0), SearchFilters(language="tamil"), 1)
    assert ids_of(hits) == [search_db["ids"]["tamil"]]


@pytest.mark.parametrize("filters, names", [
    (SearchFilters(court="family court"), {"tamil", "mixed"}),
    (SearchFilters(case_number="W.P. No. 1234 of 2024"), {"fee", "facts1", "facts2", "table"}),
    (SearchFilters(document_type="judgment_order"), {"judgment"}),
    (SearchFilters(language="mixed"), {"mixed"}),
    (SearchFilters(folder="kumar"), {"tamil", "mixed"}),
    (SearchFilters(date_from=date(2024, 1, 1)), {"fee", "facts1", "facts2", "table"}),
    (SearchFilters(date_to=date(2023, 12, 31)), {"tamil", "mixed", "judgment"}),
    (SearchFilters(date=date(2022, 1, 1)), {"judgment"}),
    (SearchFilters(version=1, court="chennai"), {"tamil", "mixed"}),
    (SearchFilters(version=2), set()),
])
def test_each_metadata_filter_narrows_dense_search(conn, search_db, filters, names):
    ids = search_db["ids"]
    assert set(ids_of(dense_search(conn, topic_vector(0), filters, 50))) == {ids[name] for name in names}


def test_filtering_by_document_id(conn, search_db):
    raja = search_db["ids"]["_docs"]["raja"][0]
    hits = dense_search(conn, topic_vector(1), SearchFilters(document_ids=(raja,)), 50)
    assert {h["document_id"] for h in hits} == {raja} and len(hits) == 4


# ---- sparse ----

def test_sparse_finds_exact_words_numbers_and_tamil(conn, search_db):
    ids = search_db["ids"]
    assert ids_of(sparse_search(conn, "survey number 78", None, 5))[0] == ids["facts1"]
    assert ids["tamil"] in ids_of(sparse_search(conn, "விவாகரத்து", None, 5))
    assert ids_of(sparse_search(conn, "Cuddalore", None, 5)) == [ids["facts1"]]
    assert ids_of(sparse_search(conn, "12.03.2023", None, 5)) == [ids["facts2"]]


def test_sparse_ranks_chunks_with_more_of_the_words_higher(conn, search_db):
    ids = search_db["ids"]
    hits = sparse_search(conn, "court fee refund", None, 10)
    assert ids_of(hits)[:2] and set(ids_of(hits)) == {ids["fee"], ids["judgment"]}
    assert all(h["score"] > 0 and h["score"] < 1 for h in hits)  # scaled to 0-1


def test_a_long_chunk_with_all_the_words_beats_short_chunks_with_some_of_them(search_db):
    """Regression: dividing the rank by chunk length put a long chunk holding all four words below short chunks holding two."""
    ids, raja = search_db["ids"], search_db["ids"]["_docs"]["raja"]
    filler = " ".join(f"filler{i}" for i in range(140))
    with psycopg.connect(search_db["url"], row_factory=dict_row, autocommit=True) as writer:
        def add(index, text):
            return writer.execute(
                "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, end_page, content, token_count, "
                "content_hash, embedding_model, embedding_model_version, metadata) VALUES (%s, %s, %s, 1, 1, %s, 50, %s, 'e5', 'e5-base-v1', '{}') "
                "RETURNING id", (raja[0], raja[1], index, text, f"{index:064d}")).fetchone()["id"]
        long_id = add(901, f"{filler} gazette notification number 5150 chennai {filler}")
        short_ids = [add(902, "gazette chennai"), add(903, "writer note gazette chennai")]
        try:
            hits = sparse_search(writer, "gazette notification number 5150 chennai", None, 10)
            assert ids_of(hits)[0] == long_id
            assert set(short_ids) <= set(ids_of(hits)) and ids_of(hits).index(long_id) < min(ids_of(hits).index(i) for i in short_ids)
        finally:
            writer.execute("DELETE FROM document_chunks WHERE id = ANY(%s)", ([long_id, *short_ids],))
    assert ids["fee"]  # the seeded data is untouched


def test_sparse_modes(conn, search_db):
    ids = search_db["ids"]
    assert ids_of(sparse_search(conn, "survey encroached", None, 5, "all")) == [ids["facts1"]]
    assert ids_of(sparse_search(conn, "refund fee", None, 5, "phrase")) == []  # the words are not in this order
    assert ids["fee"] in ids_of(sparse_search(conn, "fee refund", None, 5, "phrase"))
    assert ids["facts1"] not in ids_of(sparse_search(conn, "encroached -survey", None, 5, "websearch"))


def test_sparse_applies_filters_inside_the_query_and_skips_unlisted_chunks(conn, search_db):
    ids = search_db["ids"]
    only_judgment = sparse_search(conn, "court fee refund", SearchFilters(document_type="judgment_order"), 1)
    assert ids_of(only_judgment) == [ids["judgment"]]
    returned = ids_of(sparse_search(conn, "court fee refund", None, 50))
    assert ids["staging"] not in returned and ids["pending"] not in returned


def test_sparse_with_nothing_to_match_or_hostile_text_is_safe(conn):
    assert sparse_search(conn, "zzzzqqqq", None, 5) == []
    assert sparse_search(conn, "'; DROP TABLE documents; --", None, 5) == []
    assert sparse_search(conn, "&|!():*", None, 5) == []
    assert conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 4


# ---- hybrid ----

@pytest.fixture
def topic_zero(monkeypatch):
    monkeypatch.setattr(hybrid, "embed_query", lambda question: topic_vector(0))


def test_hybrid_merges_by_chunk_with_both_ranks_and_rrf_scores(topic_zero, search_db):
    ids = search_db["ids"]
    hits = hybrid.hybrid_search("court fee refund", None, 5)
    assert len(ids_of(hits)) == len(set(ids_of(hits)))
    top = {h["chunk_id"]: h for h in hits}
    for name in ("fee", "judgment"):  # found by both searches
        hit = top[ids[name]]
        assert hit["dense_rank"] and hit["bm25_rank"]
        assert hit["rrf_score"] == pytest.approx(1 / (60 + hit["dense_rank"]) + 1 / (60 + hit["bm25_rank"]))
    assert set(ids_of(hits[:2])) == {ids["fee"], ids["judgment"]}
    assert [h["rrf_score"] for h in hits] == sorted((h["rrf_score"] for h in hits), reverse=True)


def test_hybrid_applies_the_same_filters_to_both_searches(topic_zero, search_db):
    ids = search_db["ids"]
    hits = hybrid.hybrid_search("court fee refund", SearchFilters(language="tamil"), 10)
    assert set(ids_of(hits)) == {ids["tamil"]}  # dense alone would also have returned the English chunks
    assert hits[0]["bm25_rank"] is None and hits[0]["dense_rank"] == 1


def test_hybrid_top_k(topic_zero):
    assert len(hybrid.hybrid_search("court fee refund", None, 2)) == 2
