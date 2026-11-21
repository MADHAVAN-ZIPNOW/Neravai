"""ColBERT and multi-vector search against a real (throwaway) Postgres. Token vectors here are made up, no model is used."""
import numpy as np
import psycopg
import pytest
from psycopg.rows import dict_row

from app.db.connection import db
from app.search import multivector_index
from app.search.colbert import colbert_search, maxsim
from app.search.colbert_encoder import unit_rows
from app.search.colbert_index import store_chunk
from app.search.config import SearchConfigError
from app.search.filters import SearchFilters
from app.search.multivector import multivector_search
from tests.search_seed import needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
DIM = 128


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row) as connection:
        yield connection


def axis(*positions: int) -> np.ndarray:
    """One unit vector per position: token i points along axis i."""
    matrix = np.zeros((len(positions), DIM), dtype=np.float32)
    for row, position in enumerate(positions):
        matrix[row, position] = 1.0
    return unit_rows(matrix)


# ---- ColBERT ----

@pytest.fixture
def colbert_ready(search_db, monkeypatch):
    """Token vectors: 'fee' has tokens on axes 1,2,3; 'facts1' on 3,4,5; 'tamil' on 1,6. Others are not indexed."""
    monkeypatch.setenv("SEARCH_COLBERT_ENABLED", "true")
    ids = search_db["ids"]
    with db() as conn:
        for name, positions in (("fee", (1, 2, 3)), ("facts1", (3, 4, 5)), ("tamil", (1, 6))):
            chunk = conn.execute("SELECT id, content_hash FROM document_chunks WHERE id = %s", (ids[name],)).fetchone()
            store_chunk(conn, chunk, axis(*positions), "test-model")
    yield
    with db() as conn:
        conn.execute("DELETE FROM document_chunk_colbert_status")
        conn.execute("DELETE FROM document_chunk_token_embeddings")  # tied to the chunk, not to the status row


def test_colbert_scores_match_the_reference_maxsim_and_rank_by_it(conn, search_db, colbert_ready):
    ids = search_db["ids"]
    query = axis(1, 3)
    hits = colbert_search(conn, query, None, 10)
    assert ids_scores(hits) == pytest.approx({ids["fee"]: 2.0, ids["tamil"]: 1.0, ids["facts1"]: 1.0}, abs=1e-2)
    assert hits[0]["chunk_id"] == ids["fee"]
    assert hits[0]["score"] == pytest.approx(maxsim(query, axis(1, 2, 3)), abs=1e-2)
    assert hits[0]["score_per_token"] == pytest.approx(1.0, abs=1e-2)


def ids_scores(hits):
    return {hit["chunk_id"]: hit["score"] for hit in hits}


def test_colbert_applies_filters_inside_the_query(conn, search_db, colbert_ready):
    ids = search_db["ids"]
    hits = colbert_search(conn, axis(1, 3), SearchFilters(language="tamil"), 1)
    assert [h["chunk_id"] for h in hits] == [ids["tamil"]]
    assert colbert_search(conn, axis(1, 3), SearchFilters(court="no such court"), 5) == []


def test_colbert_top_k(conn, colbert_ready):
    assert len(colbert_search(conn, axis(1, 3), None, 2)) == 2


def test_colbert_refuses_when_disabled_unindexed_or_wrong_size(conn, search_db, monkeypatch):
    monkeypatch.delenv("SEARCH_COLBERT_ENABLED", raising=False)
    with pytest.raises(SearchConfigError, match="not enabled"):
        colbert_search(conn, axis(1), None, 5)
    monkeypatch.setenv("SEARCH_COLBERT_ENABLED", "true")
    with pytest.raises(SearchConfigError, match="no chunks are indexed"):
        colbert_search(conn, axis(1), None, 5)
    with pytest.raises(SearchConfigError, match="dimensions"):
        colbert_search(conn, np.zeros((1, 64), dtype=np.float32), None, 5)


def test_a_chunk_that_leaves_the_database_takes_its_token_vectors_with_it(conn, search_db, colbert_ready):
    with db() as writer:
        chunk = writer.execute("SELECT id, content_hash FROM document_chunks WHERE id = %s",
                               (search_db["ids"]["staging"],)).fetchone()
        store_chunk(writer, chunk, axis(7, 8), "test-model")
        writer.execute("DELETE FROM document_chunks WHERE id = %s", (chunk["id"],))
    assert conn.execute("SELECT count(*) AS n FROM document_chunk_token_embeddings WHERE chunk_id = %s",
                        (chunk["id"],)).fetchone()["n"] == 0


# ---- multi-vector ----

@pytest.fixture
def vectors_ready(search_db, monkeypatch):
    monkeypatch.setenv("SEARCH_MULTIVECTOR_ENABLED", "true")
    multivector_index.run(None, ["chunk", "section", "page"], reindex=True)
    with db() as writer:  # a table vector for the schedule chunk (the indexing command would embed it with the model)
        from app.search.vector_sql import vector_text
        writer.execute(multivector_index.INSERT_HEAD + "VALUES (%s, %s, 'table', 'SCHEDULE', NULL, %s::vector, 'e5-base-v1')",
                       (search_db["ids"]["table"], search_db["ids"]["_docs"]["raja"][1], vector_text(topic_vector(10))))
    yield
    with db() as writer:
        writer.execute("DELETE FROM document_chunk_vectors")


def test_indexing_builds_chunk_section_and_page_vectors_without_duplicates(conn, vectors_ready):
    counts = {r["vector_kind"]: r["n"] for r in conn.execute(
        "SELECT vector_kind, count(*) AS n FROM document_chunk_vectors GROUP BY 1").fetchall()}
    assert counts["chunk"] == 7  # live chunks of active versions only
    assert counts["section"] == 1  # only the FACTS section of the first document has two chunks
    before = counts["page"]
    again = multivector_index.run(None, ["chunk", "section", "page"], reindex=False)
    assert again["chunk"] == 0  # nothing new
    assert conn.execute("SELECT count(*) AS n FROM document_chunk_vectors WHERE vector_kind = 'page'").fetchone()["n"] == before


def test_a_chunk_is_found_through_its_own_vector(conn, search_db, vectors_ready):
    hits = multivector_search(conn, topic_vector(2), None, 3, ["chunk"])
    assert hits[0]["chunk_id"] in (search_db["ids"]["tamil"], search_db["ids"]["mixed"])
    assert hits[0]["matched_kind"] == "chunk" and hits[0]["score"] == pytest.approx(1.0, abs=1e-4)


def test_a_section_hit_returns_the_best_chunk_inside_the_section(conn, search_db, vectors_ready):
    ids = search_db["ids"]
    hits = multivector_search(conn, topic_vector(1), None, 5, ["section"])
    assert [h["chunk_id"] for h in hits] == [ids["facts1"]]  # facts1 points closer to the question than facts2
    assert hits[0]["matched_kind"] == "section" and set(hits[0]["kind_scores"]) == {"section"}


def test_a_page_hit_returns_a_chunk_that_covers_that_page(conn, search_db, vectors_ready):
    # page 2 is covered by facts1 and facts2, so its vector sits right at the question; facts1 is the closer of the two
    hits = multivector_search(conn, topic_vector(1), None, 5, ["page"])
    assert hits[0]["chunk_id"] == search_db["ids"]["facts1"] and hits[0]["matched_kind"] == "page"
    assert all(set(h["kind_scores"]) == {"page"} for h in hits)


def test_a_table_vector_finds_the_chunk_that_holds_the_table(conn, search_db, vectors_ready):
    hits = multivector_search(conn, topic_vector(10), None, 3, ["table"])
    assert [h["chunk_id"] for h in hits] == [search_db["ids"]["table"]] and hits[0]["matched_kind"] == "table"


def test_all_kinds_return_each_chunk_once_with_the_score_of_every_kind(conn, search_db, vectors_ready):
    hits = multivector_search(conn, topic_vector(1), None, 10)
    returned = [h["chunk_id"] for h in hits]
    assert len(returned) == len(set(returned))
    facts1 = next(h for h in hits if h["chunk_id"] == search_db["ids"]["facts1"])
    assert {"chunk", "section"} <= set(facts1["kind_scores"]) and facts1["score"] == max(facts1["kind_scores"].values())


def test_multivector_filters_apply_to_chunk_and_resolved_section_hits(conn, search_db, vectors_ready):
    assert multivector_search(conn, topic_vector(1), SearchFilters(language="tamil"), 10, ["section"]) == []
    hits = multivector_search(conn, topic_vector(1), SearchFilters(court="family court"), 3)
    assert {h["chunk_id"] for h in hits} <= {search_db["ids"]["tamil"], search_db["ids"]["mixed"]}


def test_multivector_refuses_when_disabled_or_empty(conn, search_db, monkeypatch):
    monkeypatch.delenv("SEARCH_MULTIVECTOR_ENABLED", raising=False)
    with pytest.raises(SearchConfigError, match="not enabled"):
        multivector_search(conn, topic_vector(1), None, 3)
    monkeypatch.setenv("SEARCH_MULTIVECTOR_ENABLED", "true")
    with pytest.raises(SearchConfigError, match="no vectors are indexed"):
        multivector_search(conn, topic_vector(1), None, 3)
