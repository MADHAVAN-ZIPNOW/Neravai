"""The real orchestrator against a throwaway Postgres: live-version and access filtering on every path, read-only searches, real statement timeout."""
import time

import psycopg
import pytest

from app.db.connection import db
from app.rag.retrieval.connections import PostgresConnections, prepare_connection
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.retrieval.resilience import BreakerRegistry
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.rag_helpers import settings
from tests.search_seed import needs_database, search_db, topic_vector  # noqa: F401  (fixture)
from tests.rag_helpers import plan

pytestmark = needs_database
FOUR = ("dense", "bm25", "metadata_dense", "metadata_bm25")
KUMAR_ONLY = AccessScope(folders=("clients/kumar",))
RAJA_ONLY = AccessScope(folders=("clients/raja",))


def engine(embed_topic=0, config=None):
    return ConcurrentOrchestrator(config or settings(search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000),
                                  connections=PostgresConnections(), embed=lambda text: topic_vector(embed_topic))


def ids(result, method="dense"):
    return [h["chunk_id"] for h in result.lists["q0"][method]]


def full_plan(access, text="court fee refund"):
    return plan(methods=FOUR, access=access, text=text, top_k=20, metadata=SearchFilters(court="High Court of Judicature at Madras", access=access))


def test_all_four_searches_return_live_chunks_only(search_db):
    seeded = search_db["ids"]
    result = engine().run(full_plan(UNRESTRICTED), "t1")
    assert not result.degraded and not result.unavailable
    for method in FOUR:
        found = set(ids(result, method))
        assert seeded["fee"] in found
        assert seeded["pending"] not in found and seeded["staging"] not in found  # not ACTIVE / not the live embedding tag


def test_the_access_scope_limits_every_one_of_the_four_paths(search_db):
    seeded = search_db["ids"]
    result = engine().run(full_plan(KUMAR_ONLY, "court fee refund divorce"), "t1")
    raja_and_other = {seeded["fee"], seeded["facts1"], seeded["facts2"], seeded["table"], seeded["judgment"]}
    for method in FOUR:
        assert raja_and_other.isdisjoint(ids(result, method)), method
    scoped = engine(embed_topic=2).run(plan(methods=("dense", "bm25"), access=KUMAR_ONLY, text="divorce petition"), "t2")
    assert set(ids(scoped)) <= {seeded["tamil"], seeded["mixed"]} and ids(scoped)


def test_a_user_who_may_see_nothing_gets_empty_lists_which_is_not_a_failure(search_db):
    result = engine().run(plan(methods=("dense", "bm25"), access=AccessScope(), text="court fee refund"), "t1")
    assert all(ids(result, m) == [] for m in ("dense", "bm25")) and not result.degraded and not result.unavailable


def test_a_user_filter_is_hard_on_the_unfiltered_searches_too(search_db):
    seeded = search_db["ids"]
    hard = plan(methods=("dense", "bm25"), access=UNRESTRICTED, text="court fee refund")
    hard = hard.model_copy(update={"hard_filters": SearchFilters(access=UNRESTRICTED, language="tamil")})
    result = engine().run(hard, "t1")
    assert seeded["fee"] not in ids(result) and seeded["fee"] not in ids(result, "bm25")


def test_the_search_connection_is_read_only_and_has_the_statement_timeout(search_db):
    with db() as conn:
        prepare_connection(conn, 750)
        assert conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
        assert conn.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "750ms"
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("UPDATE documents SET file_name = file_name")


def test_postgres_cancels_a_slow_query_and_the_search_is_reported_as_a_timeout(search_db, monkeypatch):
    from app.rag.retrieval import retrievers as module

    def slow(conn, query, filters, top_k, mode="any"):
        conn.execute("SELECT pg_sleep(5)")
    monkeypatch.setattr(module, "sparse_search", slow)
    started = time.monotonic()
    result = engine(config=settings(search_timeout_ms=300, retrieval_deadline_ms=3000, total_retrieval_budget_ms=3000, fallback_map={})).run(
        plan(methods=("bm25",)), "t1")
    assert time.monotonic() - started < 2.0
    assert result.runs[0].status == "timeout" and result.unavailable


def test_a_failing_dense_path_still_leaves_bm25_results_from_the_real_database(search_db):
    def broken(text):
        raise RuntimeError("model unavailable")
    orchestrator = ConcurrentOrchestrator(settings(), connections=PostgresConnections(), embed=broken, breakers=BreakerRegistry(settings()))
    result = orchestrator.run(plan(methods=("dense", "bm25"), text="court fee refund"), "t1")
    assert result.degraded and not result.unavailable and result.failed_components == ("dense", "embedding")
    assert search_db["ids"]["fee"] in ids(result, "bm25")
