"""A4 against a throwaway Postgres: whatever query intelligence adds (extracted filters, extra queries), the searches still return only live
chunks the user may see."""
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from app.rag.models import RagContext, RagRequest
from app.rag.query.models import QueryAnalysis
from app.rag.query.planner import QueryPlanner
from app.rag.query.understand_stage import UnderstandStage
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.rag_answer_helpers import scope, settings
from tests.search_seed import TAG, add_chunk, add_document, needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
RAJA = AccessScope(folders=("clients/raja",))
KUMAR = AccessScope(folders=("clients/kumar",))
FULL = {"court": "High Court of Judicature at Madras", "document_type": "petition", "language": "english", "folder_path": "clients/raja/case1",
        "case_numbers": ["WP 1234/2024"], "case_number": "WP 1234/2024", "document_date": "2024-03-10"}


@pytest.fixture
def hidden(search_db):
    """A pending version and a staged copy that match every filter a question could produce, removed afterwards."""
    with psycopg.connect(search_db["url"], row_factory=dict_row, autocommit=True) as conn:
        pending = add_document(conn, "pending-full-" + uuid.uuid4().hex[:8], version_status="PROCESSING")
        ids = {"pending": add_chunk(conn, pending, 0, "Writ petition court fee refund encroachment pending copy", 0, "PRAYER", **FULL),
               "staging": add_chunk(conn, (search_db["ids"]["_docs"]["raja"]), 20, "Writ petition court fee refund staged copy", 0, "PRAYER",
                                    tag=TAG + "~staging9", **FULL)}
        yield ids
        conn.execute("DELETE FROM document_chunks WHERE id = ANY(%s)", (list(ids.values()),))


def retrieved(question, access, analysis=None, filters=None):
    config = settings(search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000)
    ctx = RagContext(request=RagRequest(question=question, filters=filters or {}), scope=scope(access=access))
    ctx = ctx.but(analysis=analysis) if analysis else UnderstandStage(config).run(ctx)
    plan = QueryPlanner(config).plan(ctx)
    result = ConcurrentOrchestrator(config, embed=lambda text: topic_vector(0)).run(plan, "t")
    return plan, {hit["chunk_id"] for lists in result.lists.values() for hits in lists.values() for hit in hits}


def test_extracted_filters_never_reach_pending_or_staged_chunks(search_db, hidden):
    plan, found = retrieved("Show me English petitions in W.P. No. 1234 of 2024 about the court fee refund", UNRESTRICTED)
    assert plan.metadata_filters is not None and "metadata_bm25" in plan.methods
    assert search_db["ids"]["fee"] in found and not found & set(hidden.values())


def test_an_extracted_case_number_of_another_client_finds_nothing_of_theirs(search_db):
    _, found = retrieved("What does HMOP 55/2023 say about divorce?", RAJA)
    kumar = {search_db["ids"]["tamil"], search_db["ids"]["mixed"]}
    assert not found & kumar


def test_a_forged_unrestricted_extracted_filter_does_not_widen_access(search_db):
    forged = QueryAnalysis(filters=SearchFilters(language="tamil", access=UNRESTRICTED), extra_queries=("divorce petition", "விவாகரத்து"))
    _, found = retrieved("divorce petition", RAJA, analysis=forged)
    assert not found & {search_db["ids"]["tamil"], search_db["ids"]["mixed"]}  # Kumar's Tamil chunks stay invisible to a Raja-only user
    _, found_kumar = retrieved("divorce petition", KUMAR, analysis=forged)
    assert found_kumar <= {search_db["ids"]["tamil"], search_db["ids"]["mixed"]} and found_kumar


def test_extra_queries_inherit_the_scope_and_live_filter(search_db, hidden):
    analysis = QueryAnalysis(rewrite="court fee refund petition", extra_queries=("encroachment notice", "court fee refund staged"))
    plan, found = retrieved("court fee refund", RAJA, analysis=analysis)
    assert len(plan.queries) == 4  # the original, the rewrite and two extra queries
    raja = {search_db["ids"][k] for k in ("fee", "facts1", "facts2", "table")}
    assert found and found <= raja and not found & set(hidden.values())


def test_a_refinement_round_against_the_real_database_never_reaches_another_clients_chunks(search_db, hidden):
    from app.rag.metrics import RagMetrics
    from app.rag.service import RagService
    from tests.rag_answer_helpers import FakeLlm, WordCounter, model_json
    config = settings(refinement_enabled=True, search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000)
    llm = FakeLlm(model_json())
    svc = RagService(config, counter=WordCounter(), llm=llm, orchestrator=ConcurrentOrchestrator(config, embed=lambda text: topic_vector(2)),
                     metrics=RagMetrics())
    ctx = svc.runner.run(RagContext(request=RagRequest(question="What divorce relief under section 13 does the petitioner seek?"), scope=scope(access=RAJA)))
    assert ctx.usage.refinement_rounds == 1 and ctx.answer.status == "insufficient" and llm.calls == []
    kumar = {search_db["ids"]["tamil"], search_db["ids"]["mixed"]}
    found = {hit["chunk_id"] for lists in ctx.retrieval.lists.values() for hits in lists.values() for hit in hits}
    assert not found & kumar and not found & set(hidden.values()) and not {c.chunk_id for c in ctx.candidates} & kumar


def test_with_every_feature_on_no_other_clients_or_non_live_text_reaches_the_answer_prompt(search_db, hidden):
    import json
    from app.rag.metrics import RagMetrics
    from app.rag.query.settings import QuerySettings
    from app.rag.service import RagService
    from tests.rag_answer_helpers import FakeLlm, WordCounter, model_json
    config = settings(refinement_enabled=True, search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000,
                      query=QuerySettings(llm_enabled=True, translate_enabled=True, multi_query_enabled=True, decomposition_enabled=True))
    llm = FakeLlm(model_json())
    qi = FakeLlm(json.dumps({"status": "ok", "queries": ["divorce petition", "விவாகரத்து மனு"]}))
    svc = RagService(config, counter=WordCounter(), llm=llm, orchestrator=ConcurrentOrchestrator(config, embed=lambda text: topic_vector(0)),
                     metrics=RagMetrics(), qi_llm=qi)
    for question in ("court fee refund divorce petition", "Compare the court fee refund and the divorce petition"):
        svc.answer(RagRequest(question=question), scope(access=RAJA))
    assert llm.calls  # the answer model really ran, so the prompt checks below are not vacuous
    prompts = "\n".join(m["content"] for messages, _ in llm.calls for m in messages)
    assert "விவாகரத்து கோரி" not in prompts and "Hindu Marriage Act" not in prompts  # Kumar's chunks
    assert "pending copy" not in prompts and "staged copy" not in prompts and "has not passed acceptance" not in prompts
