"""An in-memory stand-in for the few Redis commands the RAG cache uses, with real expiry on a controllable clock, bytes in and out (like a client
without decode_responses), and a hard failure on any command that could touch keys outside the RAG cache prefix."""
import fnmatch
from typing import Any, Dict, List


class Clock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def b(value: Any) -> bytes:
    return value if isinstance(value, bytes) else str(value).encode("utf-8")


class FakeRedis:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.data: Dict[str, Any] = {}  # key -> dict (hash or sorted set) | bytes
        self.expires: Dict[str, float] = {}
        self.log: List[str] = []

    # ---- housekeeping ----
    def _expire_due(self) -> None:
        for key in [k for k, at in self.expires.items() if at <= self.clock()]:
            self.data.pop(key, None)
            del self.expires[key]

    def _run(self, command: str, *keys: str) -> None:
        self._expire_due()
        self.log.append(command)

    def ttl(self, key: str) -> int:
        self._expire_due()
        return -1 if key not in self.expires else int(round(self.expires[key] - self.clock()))

    def raw_dump(self) -> bytes:
        """Everything stored, as bytes (to prove no readable text is in Redis)."""
        self._expire_due()
        out = []
        for key, value in self.data.items():
            out.append(key.encode())
            out.append(repr(value).encode("latin-1", "replace") if not isinstance(value, bytes) else value)
        return b"\n".join(out)

    # ---- commands ----
    def ping(self) -> bool:
        self._run("ping")
        return True

    def flushdb(self, *args: Any, **kwargs: Any) -> None:
        raise AssertionError("FLUSHDB must never be used by the RAG cache")

    flushall = flushdb

    def keys(self, pattern: str = "*") -> List[bytes]:
        raise AssertionError("KEYS must never be used by the RAG cache (use SCAN under the ragcache: prefix)")

    def set(self, key: str, value: Any, **kwargs: Any) -> bool:
        self._run("set")
        self.data[key] = b(value)
        return True

    def get(self, key: str) -> Any:
        self._run("get")
        return self.data.get(key)

    def incrby(self, key: str, amount: int = 1) -> int:
        self._run("incrby")
        self.data[key] = b(int(self.data.get(key, b"0")) + amount)
        return int(self.data[key])

    def delete(self, *keys: str) -> int:
        self._run("delete")
        removed = 0
        for key in keys:
            if key in self.data:
                removed += 1
            self.data.pop(key, None)
            self.expires.pop(key, None)
        return removed

    def expire(self, key: str, seconds: int) -> bool:
        self._run("expire")
        if key not in self.data:
            return False
        self.expires[key] = self.clock() + seconds
        return True

    def hset(self, key: str, mapping: Dict[str, Any]) -> int:
        self._run("hset")
        table = self.data.setdefault(key, {})
        added = sum(1 for field in mapping if b(field) not in table)
        table.update({b(field): b(value) for field, value in mapping.items()})
        return added

    def hgetall(self, key: str) -> Dict[bytes, bytes]:
        self._run("hgetall")
        return dict(self.data.get(key, {}))

    def hget(self, key: str, field: str) -> Any:
        self._run("hget")
        return self.data.get(key, {}).get(b(field))

    def zadd(self, key: str, mapping: Dict[str, float]) -> int:
        self._run("zadd")
        table = self.data.setdefault(key, {})
        added = sum(1 for member in mapping if b(member) not in table)
        table.update({b(member): float(score) for member, score in mapping.items()})
        return added

    def zrem(self, key: str, *members: str) -> int:
        self._run("zrem")
        table = self.data.get(key, {})
        removed = sum(1 for member in members if table.pop(b(member), None) is not None)
        if key in self.data and not self.data[key]:
            del self.data[key]
        return removed

    def zcard(self, key: str) -> int:
        self._run("zcard")
        return len(self.data.get(key, {}))

    def _ordered(self, key: str) -> List[Any]:
        return sorted(self.data.get(key, {}).items(), key=lambda item: (item[1], item[0]))

    def zrange(self, key: str, start: int, end: int) -> List[bytes]:
        self._run("zrange")
        members = [member for member, _ in self._ordered(key)]
        end = len(members) - 1 if end == -1 else end
        return members[start:end + 1]

    def zrangebyscore(self, key: str, low: Any, high: Any) -> List[bytes]:
        self._run("zrangebyscore")
        low = float("-inf") if low == "-inf" else float(low)
        return [member for member, score in self._ordered(key) if low <= score <= float(high)]

    def scan_iter(self, match: str = "*", count: int = 10):
        self._run("scan")
        if not match.startswith("ragcache:"):
            raise AssertionError(f"SCAN outside the ragcache: prefix: {match!r}")
        self._expire_due()
        return iter([key.encode() for key in list(self.data) if fnmatch.fnmatchcase(key, match)])

    def pipeline(self, transaction: bool = True) -> "FakePipeline":
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, client: FakeRedis) -> None:
        self.client, self.queue = client, []

    def __enter__(self) -> "FakePipeline":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.queue = []

    def __getattr__(self, name: str):
        def queued(*args: Any, **kwargs: Any) -> "FakePipeline":
            self.queue.append((name, args, kwargs))
            return self
        return queued

    def execute(self) -> List[Any]:
        queue, self.queue = self.queue, []
        return [getattr(self.client, name)(*args, **kwargs) for name, args, kwargs in queue]


class BrokenRedis:
    """Every command fails like a Redis that is down."""

    def __getattr__(self, name: str):
        def fail(*args: Any, **kwargs: Any):
            raise ConnectionError("redis://:topsecret-password@redis:6379 is down")
        return fail
