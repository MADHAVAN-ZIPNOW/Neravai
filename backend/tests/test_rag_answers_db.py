"""The answer path against a real (throwaway) Postgres: real retrieval, fusion and citation checks; only the model is faked.
Covers: live-version filtering, ACL on retrieval AND on the final citation check, and a version or access rule that changes while the model works."""
import psycopg
import pytest
from psycopg.rows import dict_row

from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.service import RagService
from app.rag.verification.citations import PostgresChunkVisibility
from app.search.access import DENY_ALL, UNRESTRICTED, AccessScope
from tests.rag_answer_helpers import FakeLlm, WordCounter, claim, model_json, quote_from_prompt, scope, settings
from tests.search_seed import needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
RAJA_ONLY = AccessScope(folders=("clients/raja",))
KUMAR_ONLY = AccessScope(folders=("clients/kumar",))
QUESTION = "court fee refund"
RAJA_TEXTS = ("Writ petition for mandamus about the court fee refund", "encroached the property", "Order passed on the court fee refund application")
HIDDEN_TEXTS = ("version that has not passed acceptance", "staged copy of a re-run")


def quoting_model(captured: list, source_id: str = "S1"):
    """A model that does its job: it quotes the start of a source it was really given, and cites it."""
    def respond(messages, schema):
        captured.append(messages)
        quote = quote_from_prompt(messages, source_id)
        return model_json([claim(quote, [source_id], quote)], confidence="medium")
    return respond


def build(search_db, responder, topic=0):
    config = settings(search_timeout_ms=5000, retrieval_deadline_ms=8000, total_retrieval_budget_ms=8000)
    engine = ConcurrentOrchestrator(config, embed=lambda text: topic_vector(topic))
    return RagService(config, counter=WordCounter(), llm=FakeLlm(responder=responder), orchestrator=engine, metrics=RagMetrics())


def ask(service, access=UNRESTRICTED, question=QUESTION):
    return service.answer(RagRequest(question=question), scope(access=access))


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row, autocommit=True) as connection:
        yield connection


def test_a_real_question_is_answered_from_live_authorised_chunks_with_valid_citations(search_db):
    seen = []
    result = ask(build(search_db, quoting_model(seen)))
    ids = search_db["ids"]
    assert result.status == "answered" and result.answer and result.citations and result.retrieval.methods_used
    live = {ids["fee"], ids["judgment"], ids["facts1"], ids["facts2"], ids["table"], ids["tamil"], ids["mixed"]}
    assert {c.chunk_id for c in result.citations} <= live
    assert result.citations[0].quotes and f"[{result.citations[0].marker}]" in result.answer


def test_chunks_of_versions_that_are_not_active_or_are_staging_never_reach_the_model(search_db):
    seen = []
    ask(build(search_db, quoting_model(seen)))
    prompt = "\n".join(m["content"] for m in seen[0])
    assert "court fee refund" in prompt.lower() and not any(text in prompt for text in HIDDEN_TEXTS)


def test_a_restricted_user_never_receives_other_clients_text_in_the_prompt_or_the_answer(search_db):
    seen = []
    result = ask(build(search_db, quoting_model(seen)), access=KUMAR_ONLY)
    prompt = "\n".join(m["content"] for messages in seen for m in messages)
    assert not any(text in prompt for text in RAJA_TEXTS)
    kumar = search_db["ids"]["_docs"]["kumar"][0]
    assert all(c.document_id == kumar for c in result.citations) and not any(text in (result.answer or "") for text in RAJA_TEXTS)


def test_a_user_who_may_see_nothing_gets_a_refusal_and_the_model_is_never_called(search_db):
    seen = []
    result = ask(build(search_db, quoting_model(seen)), access=DENY_ALL)
    assert result.status == "insufficient" and result.answer is None and seen == [] and result.verdict.reasons == ("no_evidence",)


def test_a_version_superseded_while_the_model_works_cannot_be_cited(search_db, conn):
    ids = search_db["ids"]
    version = conn.execute("SELECT document_version_id FROM document_chunks WHERE id = %s", (ids["fee"],)).fetchone()["document_version_id"]

    def responder(messages, schema):
        conn.execute("UPDATE document_versions SET version_status = 'SUPERSEDED' WHERE id = %s", (version,))  # a new version goes live meanwhile
        quote = quote_from_prompt(messages, "S1")
        return model_json([claim(quote, ["S1"], quote)])
    try:
        result = ask(build(search_db, responder), access=RAJA_ONLY, question="court fee refund petition mandamus")
        cited = {c.chunk_id for c in result.citations}
        assert ids["fee"] not in cited and ids["table"] not in cited or result.status == "insufficient"
        assert result.status == "insufficient" and result.answer is None  # every raja chunk of that version is now not live
    finally:
        conn.execute("UPDATE document_versions SET version_status = 'ACTIVE' WHERE id = %s", (version,))


def test_an_access_rule_that_changes_while_the_model_works_removes_the_citation(search_db, conn):
    ids = search_db["ids"]
    original = conn.execute("SELECT metadata->>'folder_path' AS folder FROM document_chunks WHERE id = %s", (ids["fee"],)).fetchone()["folder"]

    def responder(messages, schema):
        conn.execute("UPDATE document_chunks SET metadata = jsonb_set(metadata, '{folder_path}', '\"clients/elsewhere\"') WHERE document_id = "
                     "(SELECT document_id FROM document_chunks WHERE id = %s)", (ids["fee"],))
        quote = quote_from_prompt(messages, "S1")
        return model_json([claim(quote, ["S1"], quote)])
    try:
        result = ask(build(search_db, responder), access=RAJA_ONLY, question="court fee refund petition mandamus")
        assert result.status == "insufficient" and result.answer is None and result.citations == []
    finally:
        conn.execute("UPDATE document_chunks SET metadata = jsonb_set(metadata, '{folder_path}', to_jsonb(%s::text)) WHERE document_id = "
                     "(SELECT document_id FROM document_chunks WHERE id = %s)", (original, ids["fee"]))


def test_a_model_that_cites_a_chunk_it_was_never_given_is_not_believed(search_db):
    def responder(messages, schema):
        return model_json([claim("Invented statement about 99 things.", ["S1"], "this sentence is in no document at all")])
    result = ask(build(search_db, responder))
    assert result.status == "insufficient" and result.answer is None and result.verdict.reasons == ("not_grounded",)


# ---- the citation check itself, straight against the database ----

def visible(chunks, scope_=UNRESTRICTED):
    return PostgresChunkVisibility().visible(chunks, scope_)


def pair(conn, chunk_id):
    row = conn.execute("SELECT document_version_id FROM document_chunks WHERE id = %s", (chunk_id,)).fetchone()
    return chunk_id, row["document_version_id"]


def test_the_citation_check_accepts_live_authorised_chunks_only(search_db, conn):
    ids = search_db["ids"]
    fee, kumar = pair(conn, ids["fee"]), pair(conn, ids["tamil"])
    assert visible([fee, kumar]) == {ids["fee"], ids["tamil"]}
    assert visible([fee, kumar], RAJA_ONLY) == {ids["fee"]} and visible([fee, kumar], KUMAR_ONLY) == {ids["tamil"]}
    assert visible([fee, kumar], DENY_ALL) == set() and visible([]) == set()


def test_the_citation_check_rejects_pending_staging_and_wrong_version_chunks(search_db, conn):
    ids = search_db["ids"]
    assert visible([pair(conn, ids["pending"])]) == set()  # its version has not passed acceptance
    assert visible([pair(conn, ids["staging"])]) == set()  # a staged copy of a re-run
    fee_id, fee_version = pair(conn, ids["fee"])
    assert visible([(fee_id, fee_version + 999)]) == set()  # the chunk is not in the version the evidence claims
    assert visible([(987654321, 1)]) == set()


def test_the_citation_check_is_read_only(search_db, conn):
    from app.rag.retrieval.connections import PostgresConnections
    with PostgresConnections().connection() as c:
        from app.rag.retrieval.connections import prepare_connection
        prepare_connection(c, 1000)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            c.execute("DELETE FROM document_chunks")


# ---- fusion keeps the same guarantees even if a search misbehaves ----

def test_fusion_drops_chunks_outside_the_scope_or_not_live_even_if_a_search_returned_them(search_db):
    from app.rag.models import PlannedQuery, RagContext, RetrievalPlan, RetrievalResult
    from app.rag.retrieval.fusion_stage import FusionStage
    from app.search.filters import SearchFilters
    ids = search_db["ids"]
    plan = RetrievalPlan(queries=(PlannedQuery(query_id="q0", text="x"),), methods=("dense",), top_k=10, hard_filters=SearchFilters(access=KUMAR_ONLY))
    hits = tuple({"chunk_id": ids[name], "score": 0.5} for name in ("fee", "judgment", "tamil", "mixed", "pending", "staging"))
    ctx = RagContext(request=RagRequest(question="x"), scope=scope(access=KUMAR_ONLY), plan=plan, retrieval=RetrievalResult(lists={"q0": {"dense": hits}}))
    candidates = FusionStage(settings()).run(ctx).candidates
    assert {c.chunk_id for c in candidates} == {ids["tamil"], ids["mixed"]}  # raja's and the other client's chunks, the pending and the staged one: gone


def test_fusion_without_the_users_scope_would_have_let_them_through_which_is_why_the_plan_carries_it(search_db):
    from app.rag.models import PlannedQuery, RagContext, RetrievalPlan, RetrievalResult
    from app.rag.retrieval.fusion_stage import FusionStage
    from app.search.filters import SearchFilters
    ids = search_db["ids"]
    plan = RetrievalPlan(queries=(PlannedQuery(query_id="q0", text="x"),), methods=("dense",), top_k=10, hard_filters=SearchFilters(access=UNRESTRICTED))
    hits = tuple({"chunk_id": ids[name], "score": 0.5} for name in ("fee", "tamil", "pending", "staging"))
    ctx = RagContext(request=RagRequest(question="x"), scope=scope(), plan=plan, retrieval=RetrievalResult(lists={"q0": {"dense": hits}}))
    assert {c.chunk_id for c in FusionStage(settings()).run(ctx).candidates} == {ids["fee"], ids["tamil"]}  # live chunks only, whoever asks
