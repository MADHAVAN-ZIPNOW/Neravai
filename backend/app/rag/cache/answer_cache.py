"""Answer cache (A6, off by default): a verified RagAnswer, sealed, returned again only after revalidation against the database.

Written only when the answer is verified (answered or conflicting, cited, quoted, no refusal), the request was not degraded, every evidence
item that reached the prompt is still live and allowed (checked again at write time), and the live-version state did not change while the
answer was computed. Refusals, unavailable answers, decomposed (combined) answers and degraded answers are never cached.
What is stored: the final API response only (not the raw model reply, not claims, not evidence), sealed with a key derived from the
request; plus ids for invalidation. On a read the entry is opened, parsed against the response contract and revalidated (revalidate.py).
Any failure (lookup, revalidation, write) is counted and traced, and the answer is simply computed fresh.
"""
import logging
from dataclasses import dataclass
from typing import Optional

from app.rag.cache.keys import API_CONTRACT_VERSION, CacheKey
from app.rag.cache.manager import CacheManager, LiveStateUnavailable
from app.rag.cache.revalidate import answer_is_verified, revalidate_answer
from app.rag.cache.sealing import SealError, open_sealed, seal
from app.rag.cache.store import Entry, EntryMeta
from app.rag.models import RagAnswer, RagContext, RagRequest, UserScope
from app.rag.observability.tracing import span
from app.rag.query.language import detect_query_language

logger = logging.getLogger("rag.cache")
NAME = "answer"


@dataclass(frozen=True)
class Lookup:
    outcome: str  # off | bypass | hit | miss | error | revalidation_failed
    answer: Optional[RagAnswer] = None
    key: Optional[CacheKey] = None
    state: Optional[str] = None
    reason: Optional[str] = None

    @property
    def request_outcome(self) -> str:
        """The value of the `cache` metric label for the whole request."""
        return {"revalidation_failed": "miss"}.get(self.outcome, self.outcome)


def kg_cache_part():
    """With the KG ON the answer depends on the graph settings too, so they are part of the key; OFF adds nothing (None), leaving every key unchanged.
    (Graph CONTENT changes are not in the key: an entry can be stale until it expires, bounded by the cache TTL.)"""
    from app.kg import settings as kg_settings
    try:
        config = kg_settings.load()
    except kg_settings.KgSettingsError:
        return None
    if not config.enabled:
        return None
    return {"kg": {name: getattr(config, name) for name in ("kg_env", "search_mode", "deep_enabled", "max_depth", "max_chunks", "max_kg_only_chunks",
                                                          "min_confidence", "fusion_weight", "protect_top")}}


class AnswerCache:
    def __init__(self, manager: CacheManager) -> None:
        self.manager = manager
        self.settings = manager.settings

    @property
    def store(self):
        return self.manager.stores[NAME]

    def lookup(self, request: RagRequest, scope: UserScope) -> Lookup:
        if not self.manager.on(NAME):
            return Lookup("off")
        if request.options.as_of is not None:
            return self._counted(Lookup("bypass", reason="as_of"))
        with span("rag.cache.lookup", rag__cache__name=NAME) as traced:
            try:
                state = self.manager.current_state()
                key = self.manager.keys.key_for(NAME, request, scope, detect_query_language(request.question), state, kg_cache_part())
                entry = self.store.get(key.key)
            except LiveStateUnavailable:
                traced.mark("failure", "live_state_unavailable")
                return self._counted(Lookup("error", reason="live_state"))
            except Exception as error:  # noqa: BLE001 - a broken cache never breaks an answer
                traced.mark("failure", type(error).__name__)
                return self._counted(Lookup("error", reason=type(error).__name__))
            if entry is None:
                traced.mark("cache_miss")
                return self._counted(Lookup("miss", key=key, state=state))
            answer, reason = self._revalidate(entry, key, request, scope)
            if reason is not None:
                traced.mark("cache_miss").set(rag__cache__reason=reason)
                self.manager.drop(NAME, key.key)
                self.manager.metrics.cache_revalidation_failed(NAME, reason)
                return self._counted(Lookup("revalidation_failed", key=key, state=state, reason=reason))
            traced.mark("cache_hit")
            return self._counted(Lookup("hit", answer=answer, key=key, state=state))

    def _counted(self, lookup: Lookup) -> Lookup:
        self.manager.metrics.cache_lookup(NAME, lookup.outcome)
        return lookup

    def _revalidate(self, entry: Entry, key: CacheKey, request: RagRequest, scope: UserScope):
        with span("rag.cache.revalidate", rag__cache__name=NAME) as traced:
            reason, answer = self._check(entry, key, request, scope)
            if reason is not None:
                traced.mark("failure", reason)
            return answer, reason

    def _check(self, entry: Entry, key: CacheKey, request: RagRequest, scope: UserScope):
        if entry.meta.contract != API_CONTRACT_VERSION:
            return "contract", None
        try:
            answer = RagAnswer.model_validate_json(open_sealed(key.seal_key, entry.sealed))
        except (SealError, ValueError):
            return "unreadable", None
        if {chunk_id for chunk_id, _ in entry.meta.chunks} != {c.chunk_id for c in answer.citations}:
            return "chunk_changed", None
        try:
            live = self.manager.checker.live_chunks(entry.meta.chunks, request.filters.to_filters(scope.access))
        except Exception as error:  # noqa: BLE001
            logger.error("rag.cache revalidation_db_error error=%s", type(error).__name__)
            return "database_error", None
        reason = revalidate_answer(answer, live, self.settings.min_quote_chars, self.settings.max_confidence)
        return reason, (answer if reason is None else None)

    def write(self, lookup: Lookup, ctx: RagContext, answer: RagAnswer) -> str:
        """stored | skipped | error. Only after a miss (or a failed revalidation) with a key."""
        if lookup.key is None or lookup.outcome not in ("miss", "revalidation_failed"):
            return "skipped"
        with span("rag.cache.write", rag__cache__name=NAME) as traced:
            try:
                reason = self._unsafe_to_store(lookup, ctx, answer)
                if reason is None:
                    self._put(lookup.key, ctx, answer)
            except Exception as error:  # noqa: BLE001 - a failed write is only a lost speed-up
                traced.mark("failure", type(error).__name__)
                self.manager.metrics.cache_write(NAME, "error")
                return "error"
            outcome = "stored" if reason is None else "skipped"
            traced.set(rag__cache__outcome=outcome, rag__cache__reason=reason)
            self.manager.metrics.cache_write(NAME, outcome)
            self.manager.metrics.cache_entries(NAME, len(self.store))
            return outcome

    def _unsafe_to_store(self, lookup: Lookup, ctx: RagContext, answer: RagAnswer) -> Optional[str]:
        if not answer_is_verified(answer) or ctx.answer is None or ctx.stop_reason:
            return "not_verified"
        if ctx.degraded or answer.retrieval.degraded or (ctx.retrieval is not None and ctx.retrieval.degraded):
            return "degraded"
        items = ctx.evidence.items if ctx.evidence else ()
        by_chunk = {item.chunk_id: item for item in items}
        if any(c.chunk_id not in by_chunk for c in answer.citations):
            return "citation_outside_evidence"
        live = self.manager.checker.live_chunks([(i.chunk_id, i.document_version_id) for i in items], ctx.request.filters.to_filters(ctx.scope.access))
        if set(live) != set(by_chunk):
            return "evidence_not_live_or_not_authorized"
        if revalidate_answer(answer, live, self.settings.min_quote_chars, self.settings.max_confidence) is not None:
            return "not_revalidatable"
        if self.manager.current_state() != lookup.state:
            return "state_changed"
        return None

    def _put(self, key: CacheKey, ctx: RagContext, answer: RagAnswer) -> None:
        versions = {item.chunk_id: item.document_version_id for item in ctx.evidence.items}
        chunks = tuple((c.chunk_id, versions[c.chunk_id]) for c in answer.citations)
        meta = EntryMeta(status=answer.status, contract=API_CONTRACT_VERSION, document_ids=tuple(sorted({c.document_id for c in answer.citations})),
                         version_ids=tuple(sorted({v for _, v in chunks})), chunk_count=len(chunks), chunks=chunks)
        payload = answer.model_copy(update={"trace_id": "cached"}).model_dump_json().encode("utf-8")  # the API response only
        self.store.put(key.key, seal(key.seal_key, payload), meta)
