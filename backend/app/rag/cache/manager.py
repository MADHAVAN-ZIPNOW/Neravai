"""The two caches together: their stores, the key builder, the live-version watcher, explicit invalidation and the admin statistics.

Invalidation, all of it safe to call at any time (a missed or extra invalidation only costs a recomputation):
- automatic: every key holds the live-version state, the AccessScope, the caller filters and the whole configuration (keys.py), so any
  change produces new keys and old entries can no longer be reached. When this process sees the live-version fingerprint change it also
  empties both stores at once (trigger `live_state_changed`), so unreachable entries do not wait for their TTL;
- TTL (RAG_CACHE_TTL_SECONDS) and the size bound (RAG_CACHE_MAX_ENTRIES, least recently used first);
- explicit: `invalidate(cache, document_ids, version_ids)` from the admin endpoint (everything, or the entries that depend on given
  documents or versions);
- on read: an entry that fails revalidation is deleted (trigger `revalidation_failed`);
- document lifecycle: deleting a document, activating a new version of it and "start fresh" call `lifecycle.py`, which reaches every manager of this
  process (and, with the Redis backend, the shared store even from a worker process that has no manager) through `invalidate()` below;
- the knowledge graph: when graph data really changes (the graph revision moves) the ingestion that changed it calls lifecycle.graph_changed; the revision is also part
  of every graph-dependent key (kg_state.py);
- permissions: when this process sees the access-rules policy change it empties both stores (trigger `permissions_changed`).
"""
import logging
import threading
import weakref
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Mapping, Optional

from app.rag.cache.keys import KeyBuilder, choose_cache_backend
from app.rag.cache.live_state import ChunkChecker, LiveState, PostgresChunkChecker, PostgresLiveState
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.cache.store import CacheStore, MemoryCacheStore
from app.rag.metrics import RagMetrics
from app.rag.observability.tracing import span
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.cache")


# ---- which store backs the caches ---------------------------------------------------------------------------------------------------------
# RAG_CACHE_BACKEND=memory (default) or redis.
#
# "redis" is granted only when BOTH hold: RAG_CACHE_KEY_SECRET is a valid stable secret (keys.choose_cache_backend: every process must derive the same
# keys, or a shared cache could never be read) and Redis answers a PING right now. Otherwise the in-process MemoryCacheStore is used, exactly as when
# nothing is configured, and the reason is logged as a code (secret_missing, secret_invalid, redis_unavailable): never the secret, the Redis address or
# any error text. This decides the store only; the cache switches (RAG_CACHE_ENABLED and the two per-cache flags) are separate and stay as they are.
NAMES = ("query", "answer")


@dataclass(frozen=True)
class StoreChoice:
    stores: Dict[str, CacheStore]
    backend: str  # the store in use: memory | redis
    requested: str
    reason: Optional[str] = None  # why it is not the requested one


def memory_stores(settings: RagSettings) -> Dict[str, CacheStore]:
    ops = settings.ops
    return {name: MemoryCacheStore(ops.cache_max_entries, ops.cache_ttl_seconds) for name in NAMES}


def redis_client() -> Any:
    from app.core.redis_client import get_cache_redis  # late import: it reads the application settings
    return get_cache_redis()


def build_stores(settings: RagSettings, environ: Optional[Mapping[str, str]] = None, client_factory: Optional[Callable[[], Any]] = None) -> StoreChoice:
    ops = settings.ops
    requested = ops.cache_backend
    backend, reason = choose_cache_backend(requested, environ)
    if backend == "redis":
        try:
            client = (client_factory or redis_client)()
            client.ping()
            stores: Dict[str, CacheStore] = {name: RedisCacheStore(client, name, ops.cache_max_entries, ops.cache_ttl_seconds) for name in NAMES}
            logger.info("rag.cache backend=redis ttl_seconds=%s max_entries=%s", ops.cache_ttl_seconds, ops.cache_max_entries)
            return StoreChoice(stores, "redis", requested)
        except Exception as error:  # noqa: BLE001 - any failure to reach Redis means the in-process cache, never a failed start
            reason = "redis_unavailable"
            logger.error("rag.cache redis_cache_not_started reason=%s error=%s: using the in-memory cache", reason, type(error).__name__)
    return StoreChoice(memory_stores(settings), "memory", requested, reason)


# ---- the manager --------------------------------------------------------------------------------------------------------------------------


class LiveStateUnavailable(RuntimeError):
    """The live-version state could not be read: the cache is not used for this request."""


LIVE_MANAGERS: "weakref.WeakSet[CacheManager]" = weakref.WeakSet()  # every manager of this process: lifecycle.py invalidates through all of them


def invalidate_in(stores: Dict[str, CacheStore], cache: str = "all", document_ids: Iterable[int] = (), version_ids: Iterable[int] = ()) -> Dict[str, int]:
    """Remove from `stores` (all of them, or the one named `cache`) the entries that depend on the given documents or versions, or every entry
    when none are given. Only the stores handed in are touched; each store removes only its own entries. Raises what a store raises."""
    documents, versions = set(document_ids), set(version_ids)
    counts = {}
    for name, store in stores.items():
        if cache not in ("all", name):
            continue
        if documents or versions:
            counts[name] = store.invalidate_where(lambda m: bool(documents & set(m.document_ids)) or bool(versions & set(m.version_ids)))
        else:
            counts[name] = store.clear()
    return counts


class CacheManager:
    def __init__(self, settings: RagSettings, metrics: RagMetrics, keys: Optional[KeyBuilder] = None, live_state: Optional[LiveState] = None,
                 checker: Optional[ChunkChecker] = None, stores: Optional[Dict[str, CacheStore]] = None) -> None:
        ops = settings.ops
        self.settings, self.metrics = settings, metrics
        self.keys = keys or KeyBuilder(settings)
        self.live_state = live_state or PostgresLiveState()
        self.checker = checker or PostgresChunkChecker()
        self.backend, self.backend_reason = "custom", None
        if stores is None:  # the store comes from RAG_CACHE_BACKEND (memory unless redis is requested AND usable)
            choice = build_stores(settings)
            if choice.backend == "redis" and self.keys.secret_source == "random":  # keys no process could ever reproduce: a shared cache would be useless
                logger.error("rag.cache redis_cache_not_started reason=secret_not_in_use: using the in-memory cache")
                choice = type(choice)(memory_stores(settings), "memory", choice.requested, "secret_not_in_use")
            stores, self.backend, self.backend_reason = choice.stores, choice.backend, choice.reason
        self.stores = stores
        self.enabled = {"query": ops.query_cache_on, "answer": ops.answer_cache_on}
        self._last_state: Optional[str] = None
        self._last_policy: Optional[str] = None
        self._lock = threading.Lock()
        LIVE_MANAGERS.add(self)

    def on(self, name: str) -> bool:
        return self.enabled[name]

    def current_state(self) -> str:
        """The live-version fingerprint now. A change since the last read empties both stores."""
        try:
            state = self.live_state.fingerprint()
        except Exception as error:  # noqa: BLE001 - no state, no cache: the request is computed normally
            logger.error("rag.cache live_state_unavailable error=%s", type(error).__name__)
            raise LiveStateUnavailable(type(error).__name__) from None
        try:
            policy = self.keys.policy()
        except Exception as error:  # noqa: BLE001 - an unreadable policy is already part of every key; there is just nothing to compare
            logger.error("rag.cache policy_unreadable error=%s", type(error).__name__)
            policy = None
        with self._lock:
            changed = self._last_state is not None and state != self._last_state
            self._last_state = state
            policy_changed = policy is not None and self._last_policy is not None and policy != self._last_policy
            if policy is not None:
                self._last_policy = policy
        if changed or policy_changed:  # the policy is in every key too, so old entries could not be read anyway; this frees them now
            self._clear_all("permissions_changed" if policy_changed else "live_state_changed")
        return state

    def _clear_all(self, trigger: str) -> None:
        for name, store in self.stores.items():
            try:
                self._count_invalidation(name, trigger, store.clear())
            except Exception as error:  # noqa: BLE001 - old entries are unreachable anyway (the live state is in every key); only their memory is not freed yet
                logger.error("rag.cache clear_failed cache=%s error=%s", name, type(error).__name__)

    def invalidate(self, cache: str = "all", document_ids: Iterable[int] = (), version_ids: Iterable[int] = (),
                   trigger: Optional[str] = None) -> Dict[str, int]:
        documents, versions = set(document_ids), set(version_ids)
        trigger = trigger or ("documents" if documents else "versions" if versions else "explicit")
        counts = {}
        with span("rag.cache.invalidate", rag__cache__name=cache, rag__cache__reason=trigger):
            for name, store in self.stores.items():
                if cache not in ("all", name):
                    continue
                removed = invalidate_in({name: store}, name, documents, versions)[name]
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
            out[name] = {"enabled": self.enabled[name], **stats, **({"backend": self.backend} if "backend" not in stats else {})}
        return out
