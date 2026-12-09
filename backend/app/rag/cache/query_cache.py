"""Query cache (A6, off by default): the result of the `retrieve` stage, the expensive part before the model (embedding plus four searches).

What is cached: for each planned query and search method, the ranked (chunk id, score, version id) list, and the search runs. No chunk
text, no query text (the queries only go into the HMAC key). On a hit the fusion stage runs as usual and reloads every chunk from the
database with the caller's filters, the AccessScope and the live/ACTIVE conditions, so text always comes fresh from the database.
Before that, the cached chunk ids are checked again (live, same version, allowed, matching the caller's filters); one that is not is an
uncertain result: the entry is deleted and the searches run.

What is never cached (the stage passes straight through): a plan with a model-made rewrite or extra queries (multi-query), sub-questions of
a decomposition, refinement rounds (the refine stage uses the plain retrieval stage), degraded or unavailable retrieval, `as_of` requests.
The key includes the plan itself (every query text and id, methods, top_k, hard and metadata filters) on top of the common key (keys.py).
Understanding, language detection, entity extraction, the rule-based rewrite and the plan are not cached: they are code-only and take
well under a millisecond, and caching them would only add a place where entity values or rewrites live.
"""
import dataclasses
import json
import logging
from typing import Any, Dict, Optional, Tuple

from app.rag.cache.keys import API_CONTRACT_VERSION, CacheKey
from app.rag.cache.kg_state import kg_cache_part
from app.rag.cache.manager import CacheManager, LiveStateUnavailable
from app.rag.cache.sealing import SealError, open_sealed, seal
from app.rag.cache.store import EntryMeta
from app.rag.models import RagContext, RetrievalPlan, RetrievalResult, SearchRun
from app.rag.observability.tracing import record_span, span
from app.rag.retrieval.stages import RetrievalStage
from app.search.filters import SearchFilters

logger = logging.getLogger("rag.cache")
NAME = "query"
REQUIRED_HIT_KEYS = frozenset({"chunk_id", "document_id", "document_version_id"})


def filters_part(filters: Optional[SearchFilters]) -> Any:
    return None if filters is None else json.loads(json.dumps(dataclasses.asdict(filters), sort_keys=True, default=str))


def plan_part(plan: RetrievalPlan) -> Dict[str, Any]:
    return {"queries": [[q.query_id, q.text] for q in plan.queries], "methods": list(plan.methods), "top_k": plan.top_k,
            "hard_filters": filters_part(plan.hard_filters), "metadata_filters": filters_part(plan.metadata_filters)}


def key_extra(plan: RetrievalPlan) -> Dict[str, Any]:
    """The plan, and, when the plan searches the knowledge graph, the graph's settings and revision: the cached lists then hold graph results, so they
    must not outlive a change of graph data. Raises GraphRevisionUnavailable (the caller then does not use the cache) when the revision cannot be read."""
    extra: Dict[str, Any] = {"plan": plan_part(plan)}
    if "kg" in plan.methods:
        extra.update(kg_cache_part() or {})
    return extra


def bypass_reason(ctx: RagContext) -> Optional[str]:
    analysis = ctx.analysis
    if not ctx.cacheable:
        return "sub_question"
    if ctx.plan is None:
        return "no_plan"
    if ctx.request.options.as_of is not None:
        return "as_of"
    if analysis is not None and analysis.rewrite_method == "model":
        return "model_rewrite"
    if analysis is not None and analysis.extra_queries:
        return "multi_query"
    return None


class CachedRetrievalStage:
    """Stands in for RetrievalStage (same name, same contract) and adds the query cache in front of it."""
    name = "retrieve"
    required = True

    def __init__(self, inner: RetrievalStage, manager: CacheManager) -> None:
        self.inner, self.manager = inner, manager

    @property
    def store(self):
        return self.manager.stores[NAME]

    def enabled(self, settings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        if not self.manager.on(NAME):
            return self.inner.run(ctx)
        reason = bypass_reason(ctx)
        if reason is not None:
            record_span("rag.cache.lookup", 0.0, "skipped", rag__cache__name=NAME, rag__cache__outcome="bypass", rag__cache__reason=reason)
            self.manager.metrics.cache_lookup(NAME, "bypass")
            return self.inner.run(ctx)
        key, state, cached = self._lookup(ctx)
        if cached is not None:
            return ctx.but(retrieval=cached, searches=cached.runs)  # no search ran: retrieval_calls is not increased
        updated = self.inner.run(ctx)
        if key is not None:
            self._write(key, state, updated)
        return updated

    def _lookup(self, ctx: RagContext) -> Tuple[Optional[CacheKey], Optional[str], Optional[RetrievalResult]]:
        with span("rag.cache.lookup", rag__cache__name=NAME) as traced:
            language = ctx.analysis.language if ctx.analysis else "unknown"
            try:
                state = self.manager.current_state()
                key = self.manager.keys.key_for(NAME, ctx.request, ctx.scope, language, state, key_extra(ctx.plan))
                entry = self.store.get(key.key)
            except LiveStateUnavailable:
                traced.mark("failure", "live_state_unavailable")
                self.manager.metrics.cache_lookup(NAME, "error")
                return None, None, None
            except Exception as error:  # noqa: BLE001 - a broken cache never breaks retrieval
                traced.mark("failure", type(error).__name__)
                self.manager.metrics.cache_lookup(NAME, "error")
                return None, None, None
            if entry is None:
                traced.mark("cache_miss")
                self.manager.metrics.cache_lookup(NAME, "miss")
                return key, state, None
            result, reason = self._revalidate(entry, key, ctx.plan)
            if reason is not None:
                traced.mark("cache_miss").set(rag__cache__reason=reason)
                self.manager.drop(NAME, key.key)
                self.manager.metrics.cache_revalidation_failed(NAME, reason)
                self.manager.metrics.cache_lookup(NAME, "revalidation_failed")
                return key, state, None
            traced.mark("cache_hit")
            self.manager.metrics.cache_lookup(NAME, "hit")
            return key, state, result

    def _revalidate(self, entry, key: CacheKey, plan: RetrievalPlan) -> Tuple[Optional[RetrievalResult], Optional[str]]:
        with span("rag.cache.revalidate", rag__cache__name=NAME) as traced:
            reason, result = None, None
            if entry.meta.contract != API_CONTRACT_VERSION:
                reason = "contract"
            else:
                try:
                    payload = json.loads(open_sealed(key.seal_key, entry.sealed))
                    result = RetrievalResult(lists={qid: {method: tuple({"chunk_id": c, "score": s, "document_version_id": v} for c, s, v in hits)
                                                          for method, hits in methods.items()} for qid, methods in payload["lists"].items()},
                                             runs=tuple(SearchRun(**run) for run in payload["runs"]), elapsed_ms=float(payload["elapsed_ms"]))
                except (SealError, ValueError, KeyError, TypeError):
                    reason = "unreadable"
            if reason is None:
                try:
                    live = self.manager.checker.live_chunks(entry.meta.chunks, plan.hard_filters)
                    if set(live) != {chunk_id for chunk_id, _ in entry.meta.chunks}:
                        reason = "not_live_or_not_authorized"
                except Exception as error:  # noqa: BLE001
                    logger.error("rag.cache revalidation_db_error error=%s", type(error).__name__)
                    reason = "database_error"
            if reason is not None:
                traced.mark("failure", reason)
                return None, reason
            return result, None

    def _write(self, key: CacheKey, state: Optional[str], ctx: RagContext) -> None:
        with span("rag.cache.write", rag__cache__name=NAME) as traced:
            result = ctx.retrieval
            reason = None
            if result is None or result.degraded or result.unavailable or ctx.stop_reason or any(r.status != "ok" for r in result.runs):
                reason = "degraded"
            elif not all(REQUIRED_HIT_KEYS <= set(hit) for methods in result.lists.values() for hits in methods.values() for hit in hits):
                reason = "incomplete_hits"  # without version and document ids an entry could not be checked or invalidated
            try:
                if reason is None and self.manager.current_state() != state:
                    reason = "state_changed"
                if reason is None:
                    self._put(key, result)
            except Exception as error:  # noqa: BLE001 - a failed write is only a lost speed-up
                traced.mark("failure", type(error).__name__)
                self.manager.metrics.cache_write(NAME, "error")
                return
            outcome = "stored" if reason is None else "skipped"
            traced.set(rag__cache__outcome=outcome, rag__cache__reason=reason)
            self.manager.metrics.cache_write(NAME, outcome)
            self.manager.metrics.cache_entries(NAME, len(self.store))

    def _put(self, key: CacheKey, result: RetrievalResult) -> None:
        hits = [h for methods in result.lists.values() for ranked in methods.values() for h in ranked]
        lists = {qid: {method: [[int(h["chunk_id"]), h.get("score"), int(h["document_version_id"])] for h in ranked]
                       for method, ranked in methods.items()} for qid, methods in result.lists.items()}
        chunks = tuple(sorted({(int(h["chunk_id"]), int(h["document_version_id"])) for h in hits}))
        payload = {"lists": lists, "runs": [run.model_dump() for run in result.runs], "elapsed_ms": result.elapsed_ms}
        meta = EntryMeta(status="retrieval", contract=API_CONTRACT_VERSION, version_ids=tuple(sorted({v for _, v in chunks})),
                         document_ids=tuple(sorted({int(h["document_id"]) for h in hits})), chunk_count=len(chunks), chunks=chunks)
        self.store.put(key.key, seal(key.seal_key, json.dumps(payload).encode("utf-8")), meta)
