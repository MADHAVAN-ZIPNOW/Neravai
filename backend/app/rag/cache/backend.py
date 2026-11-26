"""Which store backs the caches: RAG_CACHE_BACKEND=memory (default) or redis.

"redis" is granted only when BOTH hold: RAG_CACHE_KEY_SECRET is a valid stable secret (keys.choose_cache_backend: every process must derive the same
keys, or a shared cache could never be read) and Redis answers a PING right now. Otherwise the in-process MemoryCacheStore is used, exactly as when
nothing is configured, and the reason is logged as a code (secret_missing, secret_invalid, redis_unavailable): never the secret, the Redis address or
any error text. This decides the store only; the cache switches (RAG_CACHE_ENABLED and the two per-cache flags) are separate and stay as they are.
"""
import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional

from app.rag.cache.keys import choose_cache_backend
from app.rag.cache.redis_store import RedisCacheStore
from app.rag.cache.store import CacheStore, MemoryCacheStore
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.cache")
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
