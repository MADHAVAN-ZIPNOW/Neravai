"""The two caches together: their stores, the key builder, the live-version watcher, explicit invalidation and the admin statistics.

Invalidation, all of it safe to call at any time (a missed or extra invalidation only costs a recomputation):
- automatic: every key holds the live-version state, the AccessScope, the caller filters and the whole configuration (keys.py), so any
  change produces new keys and old entries can no longer be reached. When this process sees the live-version fingerprint change it also
  empties both stores at once (trigger `live_state_changed`), so unreachable entries do not wait for their TTL;
- TTL (RAG_CACHE_TTL_SECONDS) and the size bound (RAG_CACHE_MAX_ENTRIES, least recently used first);
- explicit: `invalidate(cache, document_ids, version_ids)` from the admin endpoint (everything, or the entries that depend on given
  documents or versions);
- on read: an entry that fails revalidation is deleted (trigger `revalidation_failed`).
"""
import logging
import threading
from typing import Dict, Iterable, Optional

from app.rag.cache.keys import KeyBuilder
from app.rag.cache.live_state import ChunkChecker, LiveState, PostgresChunkChecker, PostgresLiveState
from app.rag.cache.store import MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.observability.tracing import span
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.cache")
NAMES = ("query", "answer")


class LiveStateUnavailable(RuntimeError):
    """The live-version state could not be read: the cache is not used for this request."""


class CacheManager:
    def __init__(self, settings: RagSettings, metrics: RagMetrics, keys: Optional[KeyBuilder] = None, live_state: Optional[LiveState] = None,
                 checker: Optional[ChunkChecker] = None, stores: Optional[Dict[str, MemoryCacheStore]] = None) -> None:
        ops = settings.ops
        self.settings, self.metrics = settings, metrics
        self.keys = keys or KeyBuilder(settings)
        self.live_state = live_state or PostgresLiveState()
        self.checker = checker or PostgresChunkChecker()
        self.stores = stores if stores is not None else {name: MemoryCacheStore(ops.cache_max_entries, ops.cache_ttl_seconds) for name in NAMES}
        self.enabled = {"query": ops.query_cache_on, "answer": ops.answer_cache_on}
        self._last_state: Optional[str] = None
        self._lock = threading.Lock()

    def on(self, name: str) -> bool:
        return self.enabled[name]

    def current_state(self) -> str:
        """The live-version fingerprint now. A change since the last read empties both stores."""
        try:
            state = self.live_state.fingerprint()
        except Exception as error:  # noqa: BLE001 - no state, no cache: the request is computed normally
            logger.error("rag.cache live_state_unavailable error=%s", type(error).__name__)
            raise LiveStateUnavailable(type(error).__name__) from None
        with self._lock:
            changed = self._last_state is not None and state != self._last_state
            self._last_state = state
        if changed:
            for name, store in self.stores.items():
                self._count_invalidation(name, "live_state_changed", store.clear())
        return state

    def invalidate(self, cache: str = "all", document_ids: Iterable[int] = (), version_ids: Iterable[int] = ()) -> Dict[str, int]:
        documents, versions = set(document_ids), set(version_ids)
        trigger = "documents" if documents else "versions" if versions else "explicit"
        counts = {}
        with span("rag.cache.invalidate", rag__cache__name=cache, rag__cache__reason=trigger):
            for name, store in self.stores.items():
                if cache not in ("all", name):
                    continue
                if documents or versions:
                    removed = store.invalidate_where(lambda m: bool(documents & set(m.document_ids)) or bool(versions & set(m.version_ids)))
                else:
                    removed = store.clear()
                counts[name] = removed
                self._count_invalidation(name, trigger, removed)
        logger.info("rag.cache invalidated cache=%s trigger=%s counts=%s", cache, trigger, counts)
        return counts

    def drop(self, name: str, key: str) -> None:
        """Delete one entry that failed revalidation."""
        try:
            if self.stores[name].delete(key):
                self._count_invalidation(name, "revalidation_failed", 1)
        except Exception as error:  # noqa: BLE001
            logger.error("rag.cache drop_failed cache=%s error=%s", name, type(error).__name__)

    def _count_invalidation(self, name: str, trigger: str, count: int) -> None:
        if count:
            self.metrics.cache_invalidated(name, trigger, count)
        self.metrics.cache_entries(name, len(self.stores[name]))

    def stats(self) -> Dict[str, dict]:
        out = {}
        for name, store in self.stores.items():
            stats = store.stats() if hasattr(store, "stats") else {"entries": len(store)}
            out[name] = {"enabled": self.enabled[name], **stats}
        return out
