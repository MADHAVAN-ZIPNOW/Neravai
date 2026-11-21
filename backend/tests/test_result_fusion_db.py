"""Result fusion and access control against a real (throwaway) Postgres. See tests/search_seed.py."""
import psycopg
import pytest
from psycopg.rows import dict_row

from app.api.search_fusion import fuse_results
from app.db.connection import db
from app.search import multivector_index
from app.search.access import UNRESTRICTED, AccessScope
from app.search.dense import dense_search
from app.search.filters import SearchFilters
from app.search.fuse_schemas import FuseRequest
from app.search.result_fusion.models import FusionGroup, RawResult
from app.search.result_fusion.repository import PostgresFusionRepository
from app.search.result_fusion.service import QueryVariation, ResultFusionService
from app.search.result_fusion.settings import FusionSettings
from app.search.result_fusion.visibility import is_visible
from app.search.sparse import sparse_search
from tests.fusion_helpers import NOW
from tests.search_seed import TAG, needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
KUMAR_ONLY = AccessScope(folders=("clients/kumar",))
RAJA_AND_CASE = AccessScope(folders=("clients/raja",), case_numbers=("CMP 9/2022",))


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row) as connection:
        yield connection


def repository(conn):
    return PostgresFusionRepository(conn)


def everything(search_db):
    return [value for name, value in search_db["ids"].items() if not name.startswith("_")]


# ---- what is loaded ----

def test_only_live_chunks_of_active_versions_are_loaded(conn, search_db):
    ids = search_db["ids"]
    loaded = repository(conn).load_chunks(everything(search_db), None)
    assert set(loaded) == set(everything(search_db)) - {ids["staging"], ids["pending"]}
    chunk = loaded[ids["facts1"]]
    assert (chunk.embedding_model_version, chunk.version_status, chunk.version_number) == (TAG, "ACTIVE", 1)
    assert (chunk.page_start, chunk.page_end, chunk.document_id) == (1, 2, search_db["ids"]["_docs"]["raja"][0])
    assert chunk.metadata["court"].endswith("Madras") and chunk.content_hash and chunk.version_created_at.tzinfo


def test_metadata_filters_apply_when_loading(conn, search_db):
    ids = search_db["ids"]
    loaded = repository(conn).load_chunks(everything(search_db), SearchFilters(language="tamil"))
    assert set(loaded) == {ids["tamil"]}


def test_access_is_enforced_in_sql_and_agrees_with_the_python_check(conn, search_db):
    ids = search_db["ids"]
    everyone = repository(conn).load_chunks(everything(search_db), SearchFilters(access=UNRESTRICTED))
    for scope in (KUMAR_ONLY, RAJA_AND_CASE, AccessScope(document_ids=(search_db["ids"]["_docs"]["judgment"][0],)),
                  AccessScope(), AccessScope(folders=("clients",))):
        in_sql = set(repository(conn).load_chunks(everything(search_db), SearchFilters(access=scope)))
        in_python = {i for i, c in everyone.items() if scope.allows(c.document_id, c.metadata)}
        assert in_sql == in_python, scope
    assert set(repository(conn).load_chunks(everything(search_db), SearchFilters(access=KUMAR_ONLY))) == {ids["tamil"], ids["mixed"]}
    assert ids["judgment"] in repository(conn).load_chunks(everything(search_db), SearchFilters(access=RAJA_AND_CASE))
    assert repository(conn).load_chunks(everything(search_db), SearchFilters(access=AccessScope())) == {}


def test_embeddings_come_back_as_float_vectors(conn, search_db):
    ids = search_db["ids"]
    vectors = repository(conn).load_embeddings([ids["fee"], ids["tamil"], 999999])
    assert set(vectors) == {ids["fee"], ids["tamil"]} and vectors[ids["fee"]].shape == (768,)
    assert float(vectors[ids["fee"]] @ topic_vector(0)) == pytest.approx(1.0, abs=1e-5)


def test_vector_ids_map_to_chunks_only_when_they_stand_for_exactly_one(conn, search_db):
    multivector_index.run(None, ["chunk", "section"], reindex=True)
    rows = conn.execute("SELECT id, chunk_id, vector_kind FROM document_chunk_vectors").fetchall()
    chunk_row = next(r for r in rows if r["vector_kind"] == "chunk")
    section_row = next(r for r in rows if r["vector_kind"] == "section")
    mapped = repository(conn).resolve_vector_ids([chunk_row["id"], section_row["id"], 424242])
    assert mapped == {chunk_row["id"]: chunk_row["chunk_id"]}
    with db() as writer:
        writer.execute("DELETE FROM document_chunk_vectors")


# ---- the whole service on real rows ----

def test_dense_and_sparse_lists_fuse_on_the_real_tables(conn, search_db):
    ids = search_db["ids"]
    dense = dense_search(conn, topic_vector(0), None, 10)
    sparse = sparse_search(conn, "court fee refund", None, 10)
    lists_ = [QueryVariation("q1", [RawResult("q1", method, rank, hit["score"], NOW, chunk_id=hit["chunk_id"])
                                    for method, hits in (("dense", dense), ("bm25", sparse)) for rank, hit in enumerate(hits, 1)])]
    outcome = ResultFusionService(repository(conn), FusionSettings()).fuse(lists_, 20, SearchFilters(access=UNRESTRICTED))
    assert {ids["fee"], ids["judgment"]} == {r["chunk_id"] for r in outcome.results[:2]}
    assert ids["staging"] not in {r["chunk_id"] for r in outcome.results} and outcome.total_input_results == len(dense) + len(sparse)


def test_the_endpoint_returns_only_what_the_user_may_see(search_db, monkeypatch):
    ids = search_db["ids"]
    everyone = [{"query_id": "q1", "results": [{"search_method": "dense", "chunk_id": str(i), "rank": r}
                                               for r, i in enumerate(everything(search_db), 1)]}]
    body = FuseRequest(query_variations=everyone, top_k=50)
    admin = fuse_results(body, {"username": "root", "role": "admin"})
    assert {r["chunk_id"] for r in admin.results} == set(everything(search_db)) - {ids["staging"], ids["pending"]}
    monkeypatch.setenv("SEARCH_ACCESS_RULES_JSON", '{"users": {"asha": {"folders": ["clients/kumar"]}}}')
    asha = fuse_results(body, {"username": "asha", "role": "viewer"})
    assert {r["chunk_id"] for r in asha.results} == {ids["tamil"], ids["mixed"]}
    assert asha.total_unique_chunks == 2 and all(r["metadata"]["folder_path"].startswith("clients/kumar") for r in asha.results)
    monkeypatch.setenv("SEARCH_ACCESS_RULES_JSON", "{broken")
    assert fuse_results(body, {"username": "asha", "role": "viewer"}).results == []


def test_the_endpoint_applies_request_filters_and_reports_the_trace(search_db):
    ids = search_db["ids"]
    body = FuseRequest(query_variations=[{"query_id": "q1", "results": [
        {"search_method": "bm25", "chunk_id": ids["fee"], "rank": 1}, {"search_method": "bm25", "chunk_id": ids["judgment"], "rank": 2}]}],
        filters={"document_type": "judgment_order"})
    response = fuse_results(body, {"username": "root", "role": "admin"})
    assert [r["chunk_id"] for r in response.results] == [ids["judgment"]]
    assert response.trace_id and response.stats["not_available"] == 1 and response.total_input_results == 2


# ---- the earlier search methods obey access too ----

def test_dense_and_sparse_search_obey_the_access_scope(conn, search_db):
    ids = search_db["ids"]
    scoped = SearchFilters(access=KUMAR_ONLY)
    assert {h["chunk_id"] for h in dense_search(conn, topic_vector(0), scoped, 50)} == {ids["tamil"], ids["mixed"]}
    assert {h["chunk_id"] for h in sparse_search(conn, "விவாகரத்து", scoped, 50)} == {ids["tamil"], ids["mixed"]}
    assert dense_search(conn, topic_vector(0), SearchFilters(access=AccessScope()), 50) == []
    assert sparse_search(conn, "court fee refund", SearchFilters(access=AccessScope()), 50) == []


def test_is_visible_matches_what_the_database_decides(conn, search_db):
    loaded = repository(conn).load_chunks(everything(search_db), None)
    for chunk in loaded.values():
        group = FusionGroup(chunk=chunk, appearances=[])
        assert is_visible(group, TAG, KUMAR_ONLY) == KUMAR_ONLY.allows(chunk.document_id, chunk.metadata)
