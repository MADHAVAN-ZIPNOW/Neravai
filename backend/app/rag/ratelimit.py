"""Rate limit for the RAG answers endpoint: requests per minute per signed-in user, in this process.

OFF by default (RAG_RATE_LIMIT_PER_MIN=0): while off nothing is counted and the endpoint behaves exactly as before. When on, a user over the limit gets
HTTP 429 with Retry-After. The window is a sliding minute; the table of users is bounded so it cannot grow without limit. A value that cannot be read
means OFF and is logged once (a typo must not turn the endpoint into an error, and an operator will see it in the log).
Enablement strategy: set a generous limit first (for example 30), watch the 429 count in the audit log for a week, then tighten.
Multiple API processes each keep their own window: the real limit is the setting times the number of processes."""
import logging
import os
import threading
import time
from collections import OrderedDict, deque
from typing import Callable, Deque

log = logging.getLogger("rag.ratelimit")
MAX_USERS = 10_000
WINDOW_S = 60.0


def limit_per_minute() -> int:
    raw = (os.environ.get("RAG_RATE_LIMIT_PER_MIN") or "").strip()
    if not raw:
        return 0
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if not 0 <= value <= 100_000:
        if not getattr(limit_per_minute, "warned", False):
            log.warning("RAG_RATE_LIMIT_PER_MIN is not a whole number between 0 and 100000: the rate limit is OFF")
            limit_per_minute.warned = True
        return 0
    return value


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self._hits: "OrderedDict[str, Deque[float]]" = OrderedDict()

    def allow(self, user: str, limit: int) -> bool:
        if limit <= 0:
            return True                                           # off: nothing is counted
        now = self.clock()
        with self._lock:
            hits = self._hits.pop(user, None) or deque()
            while hits and now - hits[0] >= WINDOW_S:
                hits.popleft()
            allowed = len(hits) < limit
            if allowed:
                hits.append(now)
            self._hits[user] = hits                              # most recently used last
            while len(self._hits) > MAX_USERS:
                self._hits.popitem(last=False)
            return allowed

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ANSWERS = RateLimiter()
