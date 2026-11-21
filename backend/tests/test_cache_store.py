"""A6: the in-memory store is bounded, expires entries, and can be invalidated explicitly, by document or by version."""
from app.rag.cache.store import EntryMeta, MemoryCacheStore


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_an_entry_expires_after_its_ttl():
    clock = Clock()
    store = MemoryCacheStore(10, ttl_seconds=300, clock=clock)
    store.put("k", b"v", EntryMeta())
    clock.now += 299
    assert store.get("k") is not None
    clock.now += 1
    assert store.get("k") is None and len(store) == 0 and store.stats()["expirations"] == 1


def test_the_store_never_holds_more_than_max_entries_and_drops_the_least_recently_used():
    store = MemoryCacheStore(3, ttl_seconds=300)
    for name in "abc":
        store.put(name, b"v", EntryMeta())
    store.get("a")  # a is now the most recently used
    store.put("d", b"v", EntryMeta())
    assert len(store) == 3 and store.get("b") is None and store.get("a") is not None and store.stats()["evictions"] == 1
    for index in range(100):
        store.put(f"x{index}", b"v", EntryMeta())
    assert len(store) == 3


def test_explicit_invalidation_by_everything_by_document_and_by_version():
    store = MemoryCacheStore(10, ttl_seconds=300)
    store.put("a", b"v", EntryMeta(document_ids=(1,), version_ids=(10,)))
    store.put("b", b"v", EntryMeta(document_ids=(2,), version_ids=(20,)))
    store.put("c", b"v", EntryMeta(document_ids=(3,), version_ids=(30,)))
    assert store.invalidate_where(lambda m: 1 in m.document_ids) == 1 and store.get("a") is None
    assert store.invalidate_where(lambda m: 20 in m.version_ids) == 1 and store.get("b") is None
    assert store.clear() == 1 and len(store) == 0
    assert store.delete("missing") is False


def test_expired_entries_can_be_purged_in_bulk():
    clock = Clock()
    store = MemoryCacheStore(10, ttl_seconds=5, clock=clock)
    store.put("a", b"v", EntryMeta())
    clock.now += 10
    store.put("b", b"v", EntryMeta())
    assert store.purge_expired() == 1 and len(store) == 1
