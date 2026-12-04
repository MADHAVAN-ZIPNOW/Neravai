"""A6 step 3: the answer cache. A cached answer is returned only after revalidation against the current state, never to someone who could not
get it fresh, never after its sources stop being live, and a broken cache never breaks answering."""
import json

from app.rag.cache.answer_cache import NAME
from app.rag.cache.keys import API_CONTRACT_VERSION, KeyBuilder
from app.rag.cache.live_state import LiveChunk
from app.rag.cache.manager import CacheManager
from app.rag.cache.revalidate import revalidate_answer
from app.rag.cache.sealing import open_sealed, seal
from app.rag.cache.store import EntryMeta, MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest, SearchRun
from app.rag.query.language import detect_query_language
from app.search.access import AccessScope
from tests.a6_helpers import GOOD, SECRET_QUESTION, SECRET_SOURCE_1, SECRETS, FakeDb, ask, build, cache_config, keys_for, user
from tests.rag_answer_helpers import FakeLlm, model_json

ANSWER_ONLY = {"query_cache_enabled": False}


def answer_service(db=None, llm=None, store=None, keys=None, config=None, metrics=None):
    db = db or FakeDb()
    config = config or cache_config(ops=ANSWER_ONLY)
    metrics = metrics or RagMetrics()
    stores = {"answer": store if store is not None else MemoryCacheStore(config.ops.cache_max_entries, config.ops.cache_ttl_seconds),
              "query": MemoryCacheStore(10, 300)}
    manager = CacheManager(config, metrics, keys=keys or keys_for(config), live_state=db, checker=db, stores=stores)
    llm = llm or FakeLlm(GOOD)
    return build(db, llm=llm, config=config, metrics=metrics, manager=manager), db, manager, metrics, llm


def lookups(metrics, outcome):
    return metrics.registry.value("rag_cache_lookups_total", cache=NAME, outcome=outcome)


def failures(metrics, reason):
    return metrics.registry.value("rag_cache_revalidation_failures_total", cache=NAME, reason=reason)


def blind_keys(config):
    """A deliberately broken key builder that ignores the user, scope and filters: only revalidation stands in the way."""
    class Blind(KeyBuilder):
        def material(self, namespace, request, scope, language, live_state, extra=None):
            return super().material(namespace, RagRequest(question=request.question), user(), language, live_state, None)
    return Blind(config, secret=b"k" * 32, prompts={}, embedding_tag=lambda: "t", policy=lambda: "p")


def test_the_answer_cache_is_off_by_default():
    svc = build(FakeDb(), config=cache_config(ops={"cache_enabled": False}))
    assert svc.answer_cache is None and svc.cache is None


def test_a_hit_returns_the_same_verified_answer_after_revalidation_without_calling_the_model():
    svc, db, manager, metrics, llm = answer_service()
    first, second = ask(svc), ask(svc)
    assert first.status == "answered" and len(llm.calls) == 1 and lookups(metrics, "miss") == 1 and lookups(metrics, "hit") == 1
    assert second.model_dump(exclude={"trace_id", "from_cache"}) == first.model_dump(exclude={"trace_id", "from_cache"}) and second.trace_id != first.trace_id
    pairs, filters = db.checks[-1]  # the read was revalidated against the database, with this user's scope
    assert {p[0] for p in pairs} == {c.chunk_id for c in first.citations} and filters.access == user().access


def test_the_entry_is_sealed_holds_only_the_api_response_and_no_readable_text():
    svc, db, manager, _, _ = answer_service()
    result = ask(svc)
    (key, entry), = manager.stores[NAME].raw_values()
    raw = key + repr(entry.meta) + entry.sealed.decode("latin-1")
    assert not any(secret in raw for secret in SECRETS) and SECRET_QUESTION not in raw
    built = manager.keys.key_for(NAME, RagRequest(question=SECRET_QUESTION), user(), detect_query_language(SECRET_QUESTION), db.fingerprint())
    payload = json.loads(open_sealed(built.seal_key, entry.sealed))
    assert payload == {**json.loads(result.model_dump_json()), "trace_id": "cached"}  # the response object, nothing else (no raw model reply)
    assert entry.meta.chunks == ((1, 10),) and entry.meta.document_ids == (1,) and entry.meta.contract == API_CONTRACT_VERSION


def test_other_users_scopes_filters_or_configurations_never_share_an_entry():
    svc, db, manager, metrics, llm = answer_service()
    ask(svc)
    ask(svc, who=user(name="bala"))
    ask(svc, who=user(role="admin"))
    ask(svc, who=user(access=AccessScope(folders=("clients/zephyr",))))
    ask(svc, filters={"court": "Elsewhere"})
    assert lookups(metrics, "hit") == 0 and len(llm.calls) == 5
    for change in ({"claude_model": "claude-sonnet-5-5"}, {"prompt_version": "v2"}, {"search_top_k": 10}, {"quality": {"diversity_enabled": False}}):
        config = cache_config(ops=ANSWER_ONLY, **change)
        other = CacheManager(config, RagMetrics(), keys=keys_for(config), live_state=db, checker=db, stores=manager.stores)
        assert other.stores is manager.stores
        from app.rag.cache.answer_cache import AnswerCache
        assert AnswerCache(other).lookup(RagRequest(question=SECRET_QUESTION), user()).outcome == "miss", change


def test_an_unauthorised_user_never_gets_the_answer_even_with_a_key_that_ignores_scope_and_filters():
    config = cache_config(ops=ANSWER_ONLY)
    svc, db, _, metrics, _ = answer_service(keys=blind_keys(config), config=config)
    assert ask(svc).status == "answered"
    outsider = ask(svc, who=user(name="eve", access=AccessScope(folders=("clients/other",))))
    assert outsider.answer is None and outsider.citations == [] and failures(metrics, "not_live_or_not_authorized") == 1
    ask(svc)  # the failed entry was deleted: store it again
    filtered = ask(svc, filters={"document_ids": [2]})  # the caller's own filter excludes the cited document
    assert all(c.document_id == 2 for c in filtered.citations) and failures(metrics, "not_live_or_not_authorized") == 2


def test_no_cached_answer_after_its_source_stops_being_live():
    svc, db, manager, metrics, llm = answer_service()
    ask(svc)
    db.set(1, live=False)
    result = ask(svc)
    assert lookups(metrics, "hit") == 0 and all(c.chunk_id != 1 for c in result.citations) and len(llm.calls) == 2
    assert metrics.registry.value("rag_cache_invalidations_total", cache=NAME, trigger="live_state_changed") == 1


def test_revalidation_catches_what_a_missed_fingerprint_would_not():
    for change, reason in (({"live": False}, "not_live_or_not_authorized"), ({"version_id": 11}, "not_live_or_not_authorized"),
                           ({"page_start": 2, "page_end": 2}, "chunk_changed"), ({"content": "Completely different text now."}, "quote")):
        svc, db, manager, metrics, llm = answer_service()
        ask(svc)
        frozen = db.fingerprint()
        db.fingerprint = lambda frozen=frozen: frozen
        db.set(1, **change)
        ask(svc)
        assert failures(metrics, reason) == 1 and lookups(metrics, "hit") == 0 and len(llm.calls) == 2, change
        assert len(manager.stores[NAME]) <= 1


def test_refusals_unavailable_and_degraded_answers_are_never_cached():
    svc, db, manager, metrics, _ = answer_service(llm=FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources")))
    assert ask(svc).answer is None and len(manager.stores[NAME]) == 0
    svc, db, manager, metrics, _ = answer_service(llm=FakeLlm(TimeoutError("slow")))
    assert ask(svc).status == "unavailable" and len(manager.stores[NAME]) == 0
    svc, db, manager, metrics, _ = answer_service()
    original = db.run
    db.run = lambda plan, trace_id: original(plan, trace_id).model_copy(update={"degraded": True})  # flagged, no failed run
    ask(svc)
    assert len(manager.stores[NAME]) == 0
    svc, db, manager, metrics, _ = answer_service()
    original = db.run

    def one_search_failed(plan, trace_id):
        result = original(plan, trace_id)
        return result.model_copy(update={"degraded": True, "runs": result.runs + (SearchRun(method="bm25", status="timeout"),)})
    db.run = one_search_failed
    assert ask(svc).retrieval.degraded and len(manager.stores[NAME]) == 0


def test_a_refusal_planted_in_the_cache_is_never_returned():
    svc, db, manager, metrics, llm = answer_service()
    request = RagRequest(question=SECRET_QUESTION)
    key = manager.keys.key_for(NAME, request, user(), detect_query_language(SECRET_QUESTION), db.fingerprint())
    refusal = ask(answer_service(llm=FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources")))[0])
    manager.stores[NAME].put(key.key, seal(key.seal_key, refusal.model_dump_json().encode()), EntryMeta(contract=API_CONTRACT_VERSION))
    result = ask(svc)
    assert result.status == "answered" and len(llm.calls) == 1 and failures(metrics, "chunk_changed") + failures(metrics, "status") == 1


def test_an_entry_from_another_contract_or_unreadable_is_refused():
    for meta, value, reason in ((EntryMeta(contract="rag-answers.v0"), b"x", "contract"), (EntryMeta(contract=API_CONTRACT_VERSION), b"junk" * 20, "unreadable")):
        svc, db, manager, metrics, llm = answer_service()
        key = manager.keys.key_for(NAME, RagRequest(question=SECRET_QUESTION), user(), detect_query_language(SECRET_QUESTION), db.fingerprint())
        manager.stores[NAME].put(key.key, value, meta)
        assert ask(svc).status == "answered" and failures(metrics, reason) == 1


def test_source_links_and_confidence_above_the_ceiling_fail_revalidation():
    svc, db, *_ = answer_service()
    answer = ask(svc)
    live = {1: LiveChunk(1, 1, 10, 1, 1, 1, "FACTS", SECRET_SOURCE_1)}
    assert revalidate_answer(answer, live, 8, "medium") is None
    linked = answer.model_copy(update={"citations": [answer.citations[0].model_copy(update={"source_url": "/files/1"})]})
    assert revalidate_answer(linked, live, 8, "medium") == "source_link"
    assert revalidate_answer(answer.model_copy(update={"confidence": "high"}), live, 8, "medium") == "confidence"
    assert revalidate_answer(answer, {}, 8, "medium") == "not_live_or_not_authorized"


def test_a_broken_cache_never_breaks_answering():
    class Broken(MemoryCacheStore):
        def get(self, key):
            raise RuntimeError("down")

        def put(self, key, sealed, meta):
            raise RuntimeError("down")

    svc, db, _, metrics, _ = answer_service(store=Broken(10, 300))
    assert ask(svc).status == "answered" and lookups(metrics, "error") == 1
    svc, db, _, metrics, _ = answer_service()
    db.fingerprint_fails = True
    assert ask(svc).status == "answered" and lookups(metrics, "error") == 1
    svc, db, _, metrics, _ = answer_service()
    ask(svc)
    db.checker_fails = True
    frozen = db.fingerprint()
    assert ask(svc).status in ("answered", "insufficient", "unavailable") and failures(metrics, "database_error") == 1
    assert frozen


def test_a_write_is_skipped_when_the_live_state_changed_while_answering():
    db = FakeDb()
    svc, db, manager, metrics, _ = answer_service(db=db)
    states = iter(["s1", "s2", "s2", "s2"])
    db.fingerprint = lambda: next(states)
    ask(svc)
    assert len(manager.stores[NAME]) == 0 and metrics.registry.value("rag_cache_writes_total", cache=NAME, outcome="skipped") == 1


def test_ttl_explicit_invalidation_by_document_and_the_size_bound():
    clock = [0.0]
    store = MemoryCacheStore(2, 300, clock=lambda: clock[0])
    svc, db, manager, metrics, llm = answer_service(store=store)
    ask(svc)
    clock[0] = 301
    ask(svc)
    assert len(llm.calls) == 2
    assert manager.invalidate(NAME, document_ids=[1]) == {NAME: 1}
    ask(svc)
    assert len(llm.calls) == 3
    assert manager.invalidate("all") == {"query": 0, NAME: 1}
    for index in range(4):
        ask(svc, question=f"When did Zephyrine Quillfeather file the Brontide writ petition {index}?")
    assert len(store) <= 2


def test_a_decomposed_answer_is_never_cached():
    config = cache_config(ops=ANSWER_ONLY, query={"decomposition_enabled": True})
    svc, db, manager, _, _ = answer_service(config=config)
    ask(svc, question="When did Zephyrine Quillfeather file the Brontide petition? Who opposed the Brontide petition at Marrowvale?")
    assert len(manager.stores[NAME]) == 0


# ---- conversation context and the answer cache (Phase 1) -------------------------------------------------------------------------------------

def test_a_repeated_follow_up_is_answered_from_the_cache_and_first_turn_keys_are_unchanged(monkeypatch):
    from app.api import rag_answers
    from app.rag.models import HistoryTurn
    monkeypatch.setattr(rag_answers.answer_history, "recent_context", lambda *args: [{"role": "user", "content": "earlier"}])
    monkeypatch.setattr(rag_answers, "standalone_question", lambda question, context, model: SECRET_QUESTION)  # the rewrite (a separate, earlier call)
    svc, db, manager, metrics, llm = answer_service()
    who = user()

    def follow_up(**changes):
        request = RagRequest(question="and when was it filed?", conversation_id="7", history=[HistoryTurn(role="user", content="sent by the browser")], **changes)
        return svc.answer(rag_answers.standalone_request(request, {"username": "asha"}, who, svc.settings), who)
    first, second = follow_up(), follow_up()
    assert first.status == "answered" and len(llm.calls) == 1 and lookups(metrics, "miss") == 1 and lookups(metrics, "hit") == 1  # the 2nd one never reaches Claude
    ask(svc)  # the same question typed in full shares the entry: the key is the standalone question alone (the history is dropped)
    assert len(llm.calls) == 1 and lookups(metrics, "hit") == 2
    # a normal first-turn request (no conversation id, or not a follow-up) is passed through untouched, so its key is what it always was
    builder = keys_for(cache_config(ops=ANSWER_ONLY))
    plain = RagRequest(question=SECRET_QUESTION, history=[HistoryTurn(role="user", content="hello")])
    assert rag_answers.standalone_request(plain, {"username": "asha"}, who, svc.settings) is plain
    typed = RagRequest(question="and when was it filed?", history=[HistoryTurn(role="user", content="hello")])
    assert rag_answers.standalone_request(typed, {"username": "asha"}, who, svc.settings) is typed  # no conversation_id: no rewrite
    key = lambda request: builder.key_for("answer", request, who, "english", "s").key  # noqa: E731
    assert key(plain) != key(RagRequest(question=SECRET_QUESTION))  # the history is still part of the key, as before
