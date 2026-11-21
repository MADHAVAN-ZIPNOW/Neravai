"""The cache store: in memory, bounded, with a TTL, explicit invalidation and safe metadata only.

An entry is (sealed value, safe metadata): the value is encrypted (sealing.py); the metadata holds ids, counts and codes that invalidation
and the admin view need (document and version ids, a status code, the contract version), never text. The store is process-local: a restart
empties it, and nothing is written to disk, Redis or the database. Least-recently-used entries are evicted past `max_entries`.
"""
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, Optional, Protocol, Tuple


@dataclass(frozen=True)
class EntryMeta:
    """Safe metadata. Ids and codes only."""
    status: str = ""  # e.g. "answered", "retrieval"
    contract: str = ""
    document_ids: Tuple[int, ...] = ()
    version_ids: Tuple[int, ...] = ()
    chunk_count: int = 0
    chunks: Tuple[Tuple[int, int], ...] = ()  # (chunk_id, document_version_id) the entry depends on, re-checked on every read


@dataclass
class Entry:
    sealed: bytes = field(repr=False)
    meta: EntryMeta
    created_at: float
    expires_at: float


class CacheStore(Protocol):
    def get(self, key: str) -> Optional[Entry]: ...

    def put(self, key: str, sealed: bytes, meta: EntryMeta) -> None: ...

    def delete(self, key: str) -> bool: ...

    def clear(self) -> int: ...

    def invalidate_where(self, predicate: Callable[[EntryMeta], bool]) -> int: ...

    def __len__(self) -> int: ...


class MemoryCacheStore:
    def __init__(self, max_entries: int, ttl_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        if max_entries < 1 or ttl_seconds <= 0:
            raise ValueError("a cache needs at least one entry and a positive TTL")
        self.max_entries, self.ttl_seconds, self.clock = max_entries, float(ttl_seconds), clock
        self._entries: "OrderedDict[str, Entry]" = OrderedDict()
        self._lock = threading.Lock()
        self.evictions = 0
        self.expirations = 0

    def get(self, key: str) -> Optional[Entry]:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if self.clock() >= entry.expires_at:
                del self._entries[key]
                self.expirations += 1
                return None
            self._entries.move_to_end(key)
            return entry

    def put(self, key: str, sealed: bytes, meta: EntryMeta) -> None:
        now = self.clock()
        with self._lock:
            self._entries[key] = Entry(sealed=sealed, meta=meta, created_at=now, expires_at=now + self.ttl_seconds)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
                self.evictions += 1

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._entries.pop(key, None) is not None

    def clear(self) -> int:
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            return count

    def invalidate_where(self, predicate: Callable[[EntryMeta], bool]) -> int:
        with self._lock:
            doomed = [key for key, entry in self._entries.items() if predicate(entry.meta)]
            for key in doomed:
                del self._entries[key]
            return len(doomed)

    def purge_expired(self) -> int:
        now = self.clock()
        with self._lock:
            doomed = [key for key, entry in self._entries.items() if now >= entry.expires_at]
            for key in doomed:
                del self._entries[key]
            self.expirations += len(doomed)
            return len(doomed)

    def raw_values(self) -> Iterable[Tuple[str, Entry]]:
        """Every stored (key, entry), for the tests that prove no text is stored. Not used by the application."""
        with self._lock:
            return list(self._entries.items())

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {"entries": len(self._entries), "max_entries": self.max_entries, "ttl_seconds": int(self.ttl_seconds),
                    "evictions": self.evictions, "expirations": self.expirations}

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
