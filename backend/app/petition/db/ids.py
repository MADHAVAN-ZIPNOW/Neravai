"""Primary keys of the petition tables are UUIDs, made by the application (UUID version 7).

Version 7 puts the creation time in the first 48 bits, so ids still sort in the order the rows were created: lists
that were ordered by `id` (newest build first, chat messages, build events) keep working, and the primary-key index
stays compact because new rows land at its end. A counter keeps ids from one process increasing inside the same
millisecond. An id says nothing about how many rows exist, so it is safe to show in a URL.
"""
import os
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = 0
_counter = 0


def new_id() -> uuid.UUID:
    """A new, time-ordered UUID (version 7, RFC 9562)."""
    global _last_ms, _counter
    with _lock:
        now = time.time_ns() // 1_000_000
        if now <= _last_ms:  # same millisecond (or the clock stepped back): keep counting up
            now = _last_ms
            _counter += 1
            if _counter > 0xFFF:  # 4096 ids in one millisecond: move to the next one
                now += 1
                _counter = 0
        else:
            _counter = int.from_bytes(os.urandom(2), "big") & 0x3FF  # random start, room left to count up
        _last_ms = now
        counter = _counter
    random_tail = int.from_bytes(os.urandom(8), "big") & 0x3FFFFFFFFFFFFFFF
    value = (now << 80) | (0x7 << 76) | (counter << 64) | (0x2 << 62) | random_tail
    return uuid.UUID(int=value)
