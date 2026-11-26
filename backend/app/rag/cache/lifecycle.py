"""Document lifecycle -> cache invalidation. Called when a document is deleted, when a new version of it is activated (an update, a re-run, an archived
or older version coming back live: they all end in the same activation) and when everything is wiped ("start fresh"); also available for a permission
change. It only DROPS cache entries, through the existing invalidation (manager.invalidate_in, by document or version ids), so it can never make an answer
wrong: a missed or extra invalidation costs a recomputation, because every key already holds the live-version state, the access scope and the policy, and
every cached answer is revalidated against PostgreSQL on every read.

Who is reached:
- every CacheManager of this process (the API's services), whichever backend they use;
- with RAG_CACHE_BACKEND=redis, the shared Redis store even from a process that has no manager (a pipeline worker runs the activation): it opens
  RedisCacheStore handles on the same `ragcache:` keys and invalidates through them, so every API worker sees it at once;
- with the memory backend a worker cannot reach the API's memory: those entries are dropped on the API's next request, when it sees the live-version
  fingerprint change (trigger live_state_changed), and revalidation refuses anything stale before that.
Nothing here raises: a Redis error, unreadable settings or a broken manager become a result with error codes (exception class names only), and the
document operation that called it carries on. Nothing is read or deleted outside the cache's own prefix, and nothing is invalidated while both caches
are switched off.
"""
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Optional, Sequence, Tuple

from app.rag.cache.backend import NAMES, redis_client
from app.rag.cache.keys import choose_cache_backend
from app.rag.cache.manager import LIVE_MANAGERS, CacheManager, invalidate_in
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.cache")


@dataclass(frozen=True)
class Invalidation:
    removed: Dict[str, int] = field(default_factory=dict)  # entries dropped, per cache (query, answer)
    shared: bool = False  # the shared Redis store was reached
    errors: Tuple[str, ...] = ()  # exception class names of what failed
    skipped: Optional[str] = None  # caches_off | settings_unreadable: nothing was attempted

    @property
    def total(self) -> int:
        return sum(self.removed.values())


def _redis_backed(manager: CacheManager) -> Optional[set]:
    clients = {id(store.client) for store in manager.stores.values() if isinstance(store, RedisCacheStore)}
    return clients or None


def _merge(into: Dict[str, int], counts: Dict[str, int]) -> None:
    for name, count in counts.items():
        into[name] = into.get(name, 0) + count


def _run(documents: Iterable[int], versions: Iterable[int], trigger: str, managers: Optional[Sequence[CacheManager]],
         settings: Optional[RagSettings], client_factory: Optional[Callable[[], Any]]) -> Invalidation:
    documents, versions = tuple(documents), tuple(versions)
    try:
        settings = settings or RagSettings.from_env()
    except Exception as error:  # noqa: BLE001 - settings that cannot be read mean the API cannot run its caches either
        logger.error("rag.cache lifecycle_invalidation_skipped reason=settings_unreadable error=%s", type(error).__name__)
        return Invalidation(skipped="settings_unreadable", errors=(type(error).__name__,))
    ops = settings.ops
    if not (ops.query_cache_on or ops.answer_cache_on):
        return Invalidation(skipped="caches_off")
    removed: Dict[str, int] = {}
    errors = []
    shared, seen = False, set()
    for manager in (list(LIVE_MANAGERS) if managers is None else list(managers)):
        clients = _redis_backed(manager)
        if clients is not None:
            if clients <= seen:  # another manager already invalidated this same Redis
                continue
            seen |= clients
            shared = True
        try:
            _merge(removed, manager.invalidate("all", documents, versions, trigger=trigger))
        except Exception as error:  # noqa: BLE001 - a broken store must not stop the others or the document operation
            errors.append(type(error).__name__)
            logger.error("rag.cache lifecycle_invalidation_failed trigger=%s error=%s", trigger, type(error).__name__)
    if not shared and choose_cache_backend(ops.cache_backend)[0] == "redis":  # a worker: no manager here, but the shared store is reachable
        try:
            client = (client_factory or redis_client)()
            stores = {name: RedisCacheStore(client, name, ops.cache_max_entries, ops.cache_ttl_seconds) for name in NAMES}
            _merge(removed, invalidate_in(stores, "all", documents, versions))
            shared = True
        except Exception as error:  # noqa: BLE001 - entries stay until their TTL or their next read, which revalidates them
            errors.append(type(error).__name__)
            logger.error("rag.cache lifecycle_invalidation_failed trigger=%s backend=redis error=%s", trigger, type(error).__name__)
    logger.info("rag.cache lifecycle_invalidated trigger=%s documents=%d versions=%d removed=%s shared=%s errors=%s", trigger, len(documents),
                len(versions), removed, shared, list(errors))
    return Invalidation(removed=removed, shared=shared, errors=tuple(errors))


def _safe(call: Callable[[], Invalidation]) -> Invalidation:
    try:
        return call()
    except Exception as error:  # noqa: BLE001 - the caller is a document operation: it must never fail because of the cache
        logger.error("rag.cache lifecycle_invalidation_failed error=%s", type(error).__name__)
        return Invalidation(errors=(type(error).__name__,))


def document_deleted(document_id: int, managers: Optional[Sequence[CacheManager]] = None, settings: Optional[RagSettings] = None,
                     client_factory: Optional[Callable[[], Any]] = None) -> Invalidation:
    """Every cached answer and retrieval that depends on the document (any of its versions)."""
    return _safe(lambda: _run([document_id], (), "documents", managers, settings, client_factory))


def version_activated(document_id: int, version_id: Optional[int] = None, archived_version_ids: Iterable[int] = (),
                      managers: Optional[Sequence[CacheManager]] = None, settings: Optional[RagSettings] = None,
                      client_factory: Optional[Callable[[], Any]] = None) -> Invalidation:
    """A version became the live one (new upload, re-run, archived or older version back): everything cached from the document's previous versions goes."""
    return _safe(lambda: _run([document_id], [v for v in (version_id, *archived_version_ids) if v is not None], "documents", managers, settings,
                              client_factory))


def everything_changed(reason: str = "explicit", managers: Optional[Sequence[CacheManager]] = None, settings: Optional[RagSettings] = None,
                       client_factory: Optional[Callable[[], Any]] = None) -> Invalidation:
    """Every entry (start fresh, a permission change). `reason` is a bounded metrics trigger: explicit | start_fresh | permissions_changed."""
    return _safe(lambda: _run((), (), reason, managers, settings, client_factory))


def graph_changed(document_ids: Iterable[int], managers: Optional[Sequence[CacheManager]] = None, settings: Optional[RagSettings] = None,
                  client_factory: Optional[Callable[[], Any]] = None) -> Invalidation:
    """A knowledge-graph batch changed graph data (the revision moved) for these documents. The revision is already part of every graph-dependent key
    (kg_state.py), so entries built under the previous revision cannot be reached any more, in any worker; this drops the ones that depend on the changed
    documents right away and makes this process read the new revision at once. Entries for other documents are left to expire: nothing else is cleared."""
    from app.rag.cache import kg_state
    kg_state.forget()
    documents = tuple(document_ids)
    if not documents:
        return Invalidation(skipped="no_documents")
    return _safe(lambda: _run(documents, (), "graph_changed", managers, settings, client_factory))
