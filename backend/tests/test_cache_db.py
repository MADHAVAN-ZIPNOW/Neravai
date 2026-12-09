"""A6 against a real (throwaway) Postgres: the live-version fingerprint changes with every change a search could see and with nothing else,
the chunk re-check applies AccessScope, caller filters and the live/ACTIVE/same-version conditions in SQL, and a cached answer is never
returned once its source version stops being live."""
import psycopg
import pytest
from psycopg.rows import dict_row

from app.rag.cache.live_state import PostgresChunkChecker, PostgresLiveState
from app.rag.cache.manager import CacheManager
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.service import RagService
from app.rag.verification.citations import PostgresChunkVisibility
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.a6_helpers import keys_for
from tests.rag_answer_helpers import FakeLlm, WordCounter, claim, model_json, quote_from_prompt, scope, settings
from tests.search_seed import TAG, add_chunk, add_document, needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
RAJA_ONLY = AccessScope(folders=("clients/raja",))
KUMAR_ONLY = AccessScope(folders=("clients/kumar",))


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row, autocommit=True) as connection:
        yield connection


def version_of(conn, chunk_id):
    return conn.execute("SELECT document_version_id FROM document_chunks WHERE id = %s", (chunk_id,)).fetchone()["document_version_id"]


def test_the_fingerprint_is_stable_and_ignores_staging_and_pending_chunks(search_db, conn):
    state = PostgresLiveState()
    before = state.fingerprint()
    assert before == state.fingerprint() and len(before) == 64
    raja = search_db["ids"]["_docs"]["raja"]  # (document id, version id)
    staged = add_chunk(conn, raja, 50, "court fee refund staged again", 0, "PRAYER", tag=TAG + "~staging99")
    pending = add_document(conn, "pending-two", version_status="PROCESSING")
    pending_chunk = add_chunk(conn, pending, 0, "court fee refund pending", 0, "PRAYER")
    try:
        assert state.fingerprint() == before
    finally:
        conn.execute("DELETE FROM document_chunks WHERE id = ANY(%s)", ([staged, pending_chunk],))


def test_the_fingerprint_changes_with_a_new_live_chunk_a_swap_and_an_archived_version(search_db, conn):
    state = PostgresLiveState()
    before = state.fingerprint()
    raja = search_db["ids"]["_docs"]["raja"]  # (document id, version id)
    added = add_chunk(conn, raja, 60, "a new live chunk about the court fee", 0, "PRAYER", folder_path="clients/raja/case1")
    with_new = state.fingerprint()
    assert with_new != before
    conn.execute("DELETE FROM document_chunks WHERE id = %s", (added,))
    assert state.fingerprint() == before
    judgment_version = version_of(conn, search_db["ids"]["judgment"])
    conn.execute("UPDATE document_versions SET version_status = 'SUPERSEDED' WHERE id = %s", (judgment_version,))
    try:
        assert state.fingerprint() != before
    finally:
        conn.execute("UPDATE document_versions SET version_status = 'ACTIVE' WHERE id = %s", (judgment_version,))
    assert state.fingerprint() == before


def test_the_chunk_check_applies_scope_filters_version_and_live_conditions_in_sql(search_db, conn):
    ids, checker = search_db["ids"], PostgresChunkChecker()
    pairs = [(ids[name], version_of(conn, ids[name])) for name in ("fee", "tamil", "judgment", "pending", "staging")]
    everything = checker.live_chunks(pairs, SearchFilters(access=UNRESTRICTED))
    assert set(everything) == {ids["fee"], ids["tamil"], ids["judgment"]}  # never the pending version or the staging copy
    assert set(checker.live_chunks(pairs, SearchFilters(access=RAJA_ONLY))) == {ids["fee"]}
    assert set(checker.live_chunks(pairs, SearchFilters(access=KUMAR_ONLY))) == {ids["tamil"]}
    assert set(checker.live_chunks(pairs, SearchFilters(access=UNRESTRICTED, language="tamil"))) == {ids["tamil"]}
    assert set(checker.live_chunks(pairs, SearchFilters(access=UNRESTRICTED, document_ids=(ids["_docs"]["judgment"][0],)))) == {ids["judgment"]}
    assert checker.live_chunks([(ids["fee"], 999_999)], SearchFilters(access=UNRESTRICTED)) == {}  # another version
    assert checker.live_chunks(pairs, SearchFilters(access=AccessScope())) == {}  # deny-all
    assert everything[ids["fee"]].content.startswith("Writ petition") and everything[ids["fee"]].section_title == "PRAYER"


def test_a_cached_answer_is_served_after_revalidation_and_never_after_its_version_stops_being_live(search_db, conn):
    config = settings(search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000,
                      ops={"cache_enabled": True, "query_cache_enabled": True, "answer_cache_enabled": True})

    def respond(messages, schema):
        quote = quote_from_prompt(messages, "S1")
        return model_json([claim(quote, ["S1"], quote)])
    metrics, llm = RagMetrics(), FakeLlm(responder=respond)
    manager = CacheManager(config, metrics, keys=keys_for(config, embedding_tag=lambda: TAG))
    service = RagService(config, counter=WordCounter(), llm=llm, metrics=metrics, cache=manager,
                         orchestrator=ConcurrentOrchestrator(config, embed=lambda text: topic_vector(0)), visibility=PostgresChunkVisibility())
    request = RagRequest(question="court fee refund")
    first, second = service.answer(request, scope()), service.answer(request, scope())
    assert first.status == "answered" and second.model_dump(exclude={"trace_id", "from_cache"}) == first.model_dump(exclude={"trace_id", "from_cache"})
    assert len(llm.calls) == 1 and metrics.registry.value("rag_cache_lookups_total", cache="answer", outcome="hit") == 1
    outsider = service.answer(request, scope(access=KUMAR_ONLY))
    assert all(c.chunk_id not in (search_db["ids"]["fee"], search_db["ids"]["judgment"]) for c in outsider.citations)
    cited_version = version_of(conn, first.citations[0].chunk_id)
    conn.execute("UPDATE document_versions SET version_status = 'SUPERSEDED' WHERE id = %s", (cited_version,))
    try:
        third = service.answer(request, scope())
        assert all(c.chunk_id != first.citations[0].chunk_id for c in third.citations)
        assert metrics.registry.value("rag_cache_lookups_total", cache="answer", outcome="hit") == 1
    finally:
        conn.execute("UPDATE document_versions SET version_status = 'ACTIVE' WHERE id = %s", (cited_version,))
