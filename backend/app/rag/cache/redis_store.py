"""The Redis cache store (RAG_CACHE_BACKEND=redis): the same contract as MemoryCacheStore (store.py), shared by every API process and kept across restarts.

What is stored is exactly what the memory store holds: the SEALED value (encrypted and authenticated, sealing.py) and the safe metadata (ids and codes,
never text). Redis never sees a question, a chunk or an answer in the clear, and the key is an HMAC.

Layout, all under one prefix so nothing outside the RAG cache is ever read, changed or deleted (no FLUSHDB, no unprefixed pattern):
  ragcache:<name>:e:<key>        hash: sealed, meta (JSON), created. Expires by itself after the TTL (EXPIRE), so an expired entry is simply gone.
  ragcache:<name>:lru            sorted set of entry keys scored by last use: the size bound drops the least recently used first.
  ragcache:<name>:exp            sorted set of entry keys scored by expiry time: counts live entries and finds the ones Redis already expired.
  ragcache:<name>:stat:<counter> evictions and expirations, for the admin statistics.
<name> is "answer" or "query". Every method can raise a Redis error: the callers (answer cache, query cache, manager) already treat any cache error as
a miss and compute the answer normally. Only __len__ and stats() absorb errors, because they are called after the real work and must not break it.
"""
import json
import logging
import math
import time
from typing import Any, Callable, Iterable, List, Optional, Set, Tuple

from app.rag.cache.store import Entry, EntryMeta

PREFIX = "ragcache"
BATCH = 200
logger = logging.getLogger("rag.cache")


def meta_to_json(meta: EntryMeta) -> bytes:
    return json.dumps({"status": meta.status, "contract": meta.contract, "document_ids": list(meta.document_ids), "version_ids": list(meta.version_ids),
                       "chunk_count": meta.chunk_count, "chunks": [list(pair) for pair in meta.chunks]}, separators=(",", ":")).encode("utf-8")


def meta_from_json(raw: Any) -> EntryMeta:
    """Raises ValueError (or a subclass) when the stored metadata is not what meta_to_json wrote."""
    data = json.loads(raw if isinstance(raw, (str, bytes, bytearray)) else b"")
    return EntryMeta(status=str(data["status"]), contract=str(data["contract"]), document_ids=tuple(int(i) for i in data["document_ids"]),
                     version_ids=tuple(int(i) for i in data["version_ids"]), chunk_count=int(data["chunk_count"]),
                     chunks=tuple((int(a), int(b)) for a, b in data["chunks"]))


def text(value: Any) -> str:
    return value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else str(value)


def batches(items: List[str]) -> Iterable[List[str]]:
    for start in range(0, len(items), BATCH):
        yield items[start:start + BATCH]


class RedisCacheStore:
    def __init__(self, client: Any, name: str, max_entries: int, ttl_seconds: float, prefix: str = PREFIX, clock: Callable[[], float] = time.time) -> None:
        if max_entries < 1 or ttl_seconds <= 0:
            raise ValueError("a cache needs at least one entry and a positive TTL")
        if not name or not prefix or ":" in name or "*" in name or "*" in prefix:
            raise ValueError("a cache needs a plain name and prefix")
        self.client, self.name, self.max_entries, self.ttl_seconds, self.clock = client, name, max_entries, float(ttl_seconds), clock
        self._base = f"{prefix}:{name}:"
        self._entry, self._lru, self._exp, self._stat = self._base + "e:", self._base + "lru", self._base + "exp", self._base + "stat:"
        self._last_entries = 0

    # ---- the CacheStore contract ----
    def get(self, key: str) -> Optional[Entry]:
        fields = self.client.hgetall(self._entry + key)
        if not fields:
            self._forget(key)  # Redis expired it (or it was removed elsewhere): leave nothing behind in the indexes
            return None
        now = self.clock()
        try:
            sealed, meta = fields[b"sealed"], meta_from_json(fields[b"meta"])
            created = float(fields[b"created"])
        except (KeyError, ValueError, TypeError):  # not an entry this store wrote: an uncertain value is a miss, and it is removed
            logger.error("rag.cache redis_entry_unreadable cache=%s", self.name)
            self.delete(key)
            return None
        expires_at = created + self.ttl_seconds
        if now >= expires_at:  # the clock moved faster than Redis' own expiry: still a miss
            self._forget(key, drop_entry=True)
            return None
        self.client.zadd(self._lru, {key: now})
        return Entry(sealed=bytes(sealed), meta=meta, created_at=created, expires_at=expires_at)

    def put(self, key: str, sealed: bytes, meta: EntryMeta) -> None:
        now = self.clock()
        with self.client.pipeline() as pipe:  # one round trip, applied together: an entry never exists without its expiry
            pipe.hset(self._entry + key, mapping={"sealed": sealed, "meta": meta_to_json(meta), "created": repr(now)})
            pipe.expire(self._entry + key, max(1, math.ceil(self.ttl_seconds)))
            pipe.zadd(self._lru, {key: now})
            pipe.zadd(self._exp, {key: now + self.ttl_seconds})
            pipe.execute()
        self._trim()

    def delete(self, key: str) -> bool:
        with self.client.pipeline() as pipe:
            pipe.delete(self._entry + key)
            pipe.zrem(self._lru, key)
            pipe.zrem(self._exp, key)
            removed = pipe.execute()[0]
        return bool(removed)

    def clear(self) -> int:
        """Remove every entry of THIS cache and nothing else. Found by the index and by scanning this cache's own prefix (never the whole database)."""
        self.purge_expired()
        keys: Set[str] = {text(k) for k in self.client.zrange(self._exp, 0, -1)}
        keys |= {text(k)[len(self._entry):] for k in self.client.scan_iter(match=self._entry + "*", count=500)}
        self._drop(sorted(keys))
        self.client.delete(self._lru, self._exp)
        return len(keys)

    def invalidate_where(self, predicate: Callable[[EntryMeta], bool]) -> int:
        self.purge_expired()
        members = [text(k) for k in self.client.zrange(self._exp, 0, -1)]
        doomed: List[str] = []
        for group in batches(members):
            with self.client.pipeline() as pipe:
                for key in group:
                    pipe.hget(self._entry + key, "meta")
                metas = pipe.execute()
            for key, raw in zip(group, metas):
                if raw is None:
                    self._forget(key)
                    continue
                try:
                    if predicate(meta_from_json(raw)):
                        doomed.append(key)
                except (ValueError, KeyError, TypeError):
                    doomed.append(key)  # unreadable metadata cannot be proven safe: drop it
        self._drop(doomed)
        return len(doomed)

    def __len__(self) -> int:
        """The number of live entries. Called after every write for the metrics, so a Redis error here returns the last known size instead of raising."""
        try:
            self.purge_expired()
            self._last_entries = int(self.client.zcard(self._exp))
        except Exception as error:  # noqa: BLE001 - a size gauge must never break an answer
            logger.error("rag.cache redis_size_unavailable cache=%s error=%s", self.name, type(error).__name__)
        return self._last_entries

    # ---- extras the memory store also has (statistics, bulk purge, tests) ----
    def purge_expired(self) -> int:
        stale = [text(k) for k in self.client.zrangebyscore(self._exp, "-inf", self.clock())]
        if stale:
            self._drop(stale)
            self.client.incrby(self._stat + "expirations", len(stale))
        return len(stale)

    def stats(self) -> dict:
        shown = {"max_entries": self.max_entries, "ttl_seconds": int(self.ttl_seconds), "backend": "redis"}
        try:
            self.purge_expired()
            self._last_entries = int(self.client.zcard(self._exp))
            counters = {name: int(self.client.get(self._stat + name) or 0) for name in ("evictions", "expirations")}
            return {"entries": self._last_entries, **shown, **counters}
        except Exception as error:  # noqa: BLE001 - the admin view reports the problem instead of failing
            logger.error("rag.cache redis_stats_unavailable cache=%s error=%s", self.name, type(error).__name__)
            return {"entries": self._last_entries, **shown, "evictions": 0, "expirations": 0, "error": type(error).__name__}

    def raw_values(self) -> Iterable[Tuple[str, Entry]]:
        """Every stored (key, entry), for the tests that prove no text is stored. Not used by the application."""
        out = []
        for member in self.client.zrange(self._exp, 0, -1):
            key = text(member)
            fields = self.client.hgetall(self._entry + key)
            if fields:
                out.append((key, Entry(sealed=bytes(fields[b"sealed"]), meta=meta_from_json(fields[b"meta"]), created_at=float(fields[b"created"]),
                                       expires_at=float(fields[b"created"]) + self.ttl_seconds)))
        return out

    # ---- internals ----
    def _trim(self) -> None:
        self.purge_expired()
        excess = int(self.client.zcard(self._lru)) - self.max_entries
        if excess > 0:
            victims = [text(k) for k in self.client.zrange(self._lru, 0, excess - 1)]  # lowest score = least recently used
            self._drop(victims)
            self.client.incrby(self._stat + "evictions", len(victims))

    def _drop(self, keys: List[str]) -> None:
        for group in batches(list(keys)):
            with self.client.pipeline() as pipe:
                pipe.delete(*[self._entry + key for key in group])
                pipe.zrem(self._lru, *group)
                pipe.zrem(self._exp, *group)
                pipe.execute()

    def _forget(self, key: str, drop_entry: bool = False) -> None:
        """Remove `key` from the indexes (and the entry itself when asked). One that was still indexed expired: count it."""
        with self.client.pipeline() as pipe:
            if drop_entry:
                pipe.delete(self._entry + key)
            pipe.zrem(self._lru, key)
            pipe.zrem(self._exp, key)
            results = pipe.execute()
        if results[-1]:
            self.client.incrby(self._stat + "expirations", 1)
