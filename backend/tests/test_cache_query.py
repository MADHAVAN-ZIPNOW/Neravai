"""A6 step 2: the query (retrieval) cache. Off by default; a hit skips the searches but never AccessScope, caller filters or the
live-version conditions; any failure means the searches simply run."""
import json

from app.rag.cache.keys import KeyBuilder
from app.rag.cache.manager import CacheManager
from app.rag.cache.query_cache import CachedRetrievalStage, bypass_reason, plan_part
from app.rag.cache.sealing import open_sealed
from app.rag.cache.store import MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.models import RagContext, RagRequest
from app.rag.query.models import QueryAnalysis
from app.rag.query.refine_stage import RefineStage
from app.rag.retrieval.stages import RetrievalStage
from app.search.access import AccessScope
from tests.a6_helpers import SECRET_QUESTION, SECRETS, FakeDb, ask, build, cache_config, keys_for, user

QUERY_ONLY = {"answer_cache_enabled": False}


def query_service(db=None, metrics=None, store=None, keys=None, **ops):
    db = db or FakeDb()
    config = cache_config(ops={**QUERY_ONLY, **ops})
    metrics = metrics or RagMetrics()
    stores = {"query": store if store is not None else MemoryCacheStore(config.ops.cache_max_entries, config.ops.cache_ttl_seconds),
              "answer": MemoryCacheStore(10, 300)}
    manager = CacheManager(config, metrics, keys=keys or keys_for(config), live_state=db, checker=db, stores=stores)
    return build(db, config=config, metrics=metrics, manager=manager), db, manager, metrics


def lookups(metrics, outcome):
    return metrics.registry.value("rag_cache_lookups_total", cache="query", outcome=outcome)


def test_the_query_cache_is_off_by_default_and_the_plain_retrieval_stage_runs():
    svc = build(FakeDb(), config=cache_config(ops={"cache_enabled": False}))
    assert svc.cache is None and type(svc.runner.stages[3]) is RetrievalStage


def test_a_miss_searches_and_stores_and_a_hit_returns_the_same_result_without_searching():
    svc, db, manager, metrics = query_service()
    first, second = ask(svc), ask(svc)
    assert db.searches == 1 and lookups(metrics, "miss") == 1 and lookups(metrics, "hit") == 1 and len(manager.stores["query"]) == 1
    assert first.status == second.status == "answered"
    assert first.model_dump(exclude={"trace_id"}) == second.model_dump(exclude={"trace_id"})


def test_the_stored_entry_holds_ids_and_scores_only_never_text():
    svc, db, manager, _ = query_service()
    ask(svc)
    (key, entry), = manager.stores["query"].raw_values()
    raw = key + repr(entry.meta) + entry.sealed.decode("latin-1")
    assert not any(secret in raw for secret in SECRETS)
    ctx = RagContext(request=RagRequest(question=SECRET_QUESTION), scope=user())
    for stage in svc.runner.stages[:3]:  # understand, rewrite, plan: the plan is part of the key
        ctx = stage.run(ctx)
    sealed_key = manager.keys.key_for("query", ctx.request, ctx.scope, ctx.analysis.language, db.fingerprint(), {"plan": plan_part(ctx.plan)})
    payload = json.loads(open_sealed(sealed_key.seal_key, entry.sealed))
    assert set(payload) == {"lists", "runs", "elapsed_ms"} and payload["lists"]["q0"]["dense"][0][0] == 1
    assert not any(secret in json.dumps(payload) for secret in SECRETS)


def test_another_user_another_scope_or_other_filters_never_get_the_entry():
    svc, db, _, metrics = query_service()
    ask(svc)
    ask(svc, who=user(name="bala"))
    ask(svc, who=user(access=AccessScope(folders=("clients/zephyr",))))
    ask(svc, filters={"document_ids": [1]})
    assert db.searches == 4 and lookups(metrics, "hit") == 0 and lookups(metrics, "miss") == 4


def test_a_user_who_may_not_see_the_documents_gets_nothing_even_when_the_key_ignores_the_scope():
    """Defence in depth: a key builder that wrongly ignores the scope still cannot hand over another user's retrieval, because every
    hit is re-checked against the user's own filters and scope."""
    class ScopeBlindKeys(KeyBuilder):
        def material(self, namespace, request, scope, language, live_state, extra=None):
            return super().material(namespace, request, user(), language, live_state, None)  # blind to the scope, also inside the plan

    config = cache_config(ops=QUERY_ONLY)
    svc, db, _, metrics = query_service(keys=ScopeBlindKeys(config, secret=b"k" * 32, prompts={}, embedding_tag=lambda: "t", policy=lambda: "p"))
    assert ask(svc).status == "answered"
    outsider = ask(svc, who=user(name="eve", access=AccessScope(folders=("clients/other",))))
    assert outsider.status != "answered" and outsider.citations == []
    assert metrics.registry.value("rag_cache_revalidation_failures_total", cache="query", reason="not_live_or_not_authorized") == 1
    assert db.searches == 2


def test_a_chunk_that_stops_being_live_ends_the_entry_through_the_fingerprint():
    svc, db, manager, metrics = query_service()
    ask(svc)
    db.set(2, live=False)
    result = ask(svc)
    assert db.searches == 2 and lookups(metrics, "hit") == 0 and all(c.chunk_id != 2 for c in result.citations)
    assert metrics.registry.value("rag_cache_invalidations_total", cache="query", trigger="live_state_changed") == 1


def test_a_non_live_chunk_is_caught_by_revalidation_even_if_the_fingerprint_missed_it():
    svc, db, manager, metrics = query_service()
    ask(svc)
    frozen = db.fingerprint()
    db.fingerprint = lambda: frozen  # a fingerprint that failed to notice the change
    db.set(2, live=False)
    ask(svc)
    assert db.searches == 2 and metrics.registry.value("rag_cache_revalidation_failures_total", cache="query",
                                                       reason="not_live_or_not_authorized") == 1


def test_any_cache_failure_lets_retrieval_run_normally():
    class Broken(MemoryCacheStore):
        def get(self, key):
            raise RuntimeError("store down")

        def put(self, key, sealed, meta):
            raise RuntimeError("store down")

    svc, db, _, metrics = query_service(store=Broken(10, 300))
    assert ask(svc).status == "answered" and ask(svc).status == "answered" and db.searches == 2 and lookups(metrics, "error") == 2
    svc, db, _, metrics = query_service()
    db.fingerprint_fails = True
    assert ask(svc).status == "answered" and lookups(metrics, "error") == 1
    svc, db, _, metrics = query_service()
    ask(svc)
    db.checker_fails = True
    assert ask(svc).status != "unavailable" and db.searches == 2
    assert metrics.registry.value("rag_cache_writes_total", cache="query", outcome="error") == 0


def test_a_failed_write_is_counted_and_the_answer_is_unchanged():
    class WriteFails(MemoryCacheStore):
        def put(self, key, sealed, meta):
            raise RuntimeError("full disk")

    svc, db, _, metrics = query_service(store=WriteFails(10, 300))
    assert ask(svc).status == "answered" and metrics.registry.value("rag_cache_writes_total", cache="query", outcome="error") == 1


def test_ttl_expiry_explicit_invalidation_and_the_size_bound():
    clock = [0.0]
    store = MemoryCacheStore(2, 300, clock=lambda: clock[0])
    svc, db, manager, _ = query_service(store=store)
    ask(svc)
    clock[0] += 301
    ask(svc)
    assert db.searches == 2
    assert manager.invalidate("query") == {"query": 1}
    ask(svc)
    assert db.searches == 3
    for index in range(5):
        ask(svc, question=f"When did Zephyrine Quillfeather file petition number {index}?")
    assert len(store) == 2


def test_invalidation_by_document_removes_only_the_entries_that_depend_on_it():
    svc, db, manager, _ = query_service()
    ask(svc)
    assert manager.invalidate("query", document_ids=[99]) == {"query": 0}
    assert manager.invalidate("query", document_ids=[2]) == {"query": 1}


def test_model_rewrites_multi_query_sub_questions_and_refinement_are_never_cached():
    base = RagContext(request=RagRequest(question="x y z"), scope=user()).but(plan=object())
    assert bypass_reason(base) is None
    assert bypass_reason(base.but(cacheable=False)) == "sub_question"
    assert bypass_reason(base.but(analysis=QueryAnalysis(rewrite_method="model"))) == "model_rewrite"
    assert bypass_reason(base.but(analysis=QueryAnalysis(extra_queries=("a b",)))) == "multi_query"
    svc, *_ = query_service()
    refine = next(s for s in svc.runner.stages if isinstance(s, RefineStage))
    assert type(refine.retrieve) is RetrievalStage and isinstance(svc.runner.stages[3], CachedRetrievalStage)


def test_a_degraded_retrieval_is_not_stored():
    svc, db, manager, metrics = query_service()
    original = db.run

    def degraded(plan, trace_id):
        result = original(plan, trace_id)
        return result.model_copy(update={"degraded": True, "failed_components": ("bm25",)})
    db.run = degraded
    ask(svc)
    assert len(manager.stores["query"]) == 0 and metrics.registry.value("rag_cache_writes_total", cache="query", outcome="skipped") == 1
