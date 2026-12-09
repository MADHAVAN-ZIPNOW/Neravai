"""The knowledge graph's part of a cache key (A6, KG consistency).

With the graph ON (KG_ENABLED=1) an answer, and the retrieval behind it, depends on graph CONTENT as well as on documents: a new evidence edge can surface a
chunk for a question whose cached answer never cited that document. So the key carries the graph revision (graphstore/revision.py: a counter in Neo4j that
moves only when graph data really changes and is the same for every API worker and ingestion process), next to the graph settings. A graph change makes
every entry built under the old revision unreachable at once, in every worker, on the memory and the Redis backend alike, and the entries age out by TTL;
lifecycle.graph_changed additionally drops the ones that depend on the changed documents straight away. The key stays an HMAC of the whole material
(keys.py): the revision is one more input to it, so the stable secret and the HMAC-SHA256 construction are unchanged.

With the graph OFF this adds nothing (None), so every key and every cache behaves exactly as before.
If the revision cannot be read (Neo4j down or slow) the cache is NOT used for that request: the caller computes normally. Entries are never written or
served under a revision nobody could confirm.

The revision is read from Neo4j at most once per KG_REVISION_CACHE_SECONDS (default 1; 0 = every lookup) per process, failures included, so a busy API does
not add a graph round trip to every question and a dead graph is not retried on every question. That is the longest a worker can keep using the previous
revision after a change made by another process; the process that made the change forgets it at once (`forget`)."""
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

logger = logging.getLogger("rag.cache")
TTL_ENV = "KG_REVISION_CACHE_SECONDS"
DEFAULT_TTL_SECONDS = 1.0
MAX_TTL_SECONDS = 60.0
KEY_SETTINGS = ("kg_env", "search_mode", "deep_enabled", "max_depth", "max_chunks", "max_kg_only_chunks", "min_confidence", "fusion_weight", "protect_top")


class GraphRevisionUnavailable(RuntimeError):
    """The graph revision could not be read: the caches are not used for this request. `code` is a short code, never driver text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_lock = threading.Lock()
_memo: Dict[str, Tuple[float, Optional[int], Optional[str]]] = {}  # kg_env -> (valid until, revision, error code)


def ttl_seconds(environ: Optional[Mapping[str, str]] = None) -> float:
    raw = (os.environ if environ is None else environ).get(TTL_ENV)
    try:
        return min(MAX_TTL_SECONDS, max(0.0, float(raw))) if raw is not None and raw.strip() else DEFAULT_TTL_SECONDS
    except ValueError:
        return DEFAULT_TTL_SECONDS


def forget(kg_env: Optional[str] = None) -> None:
    """Drop what was remembered, so the next lookup reads the graph (called by the process that has just changed it)."""
    with _lock:
        if kg_env is None:
            _memo.clear()
        else:
            _memo.pop(kg_env, None)


def read_from_graph(kg_env: str) -> int:
    from app.kg.graphstore import driver as graph_driver, revision  # late import: nothing here connects unless KG is on and a lookup happens
    with graph_driver.session() as session:
        return revision.read(session, kg_env)


def graph_revision(kg_env: str, reader: Optional[Callable[[str], int]] = None, clock: Callable[[], float] = time.monotonic) -> int:
    """The graph's current revision. Raises GraphRevisionUnavailable (also remembered for the same short time)."""
    ttl, now = ttl_seconds(), clock()
    with _lock:
        known = _memo.get(kg_env)
    if known is not None and ttl > 0 and now < known[0]:
        if known[1] is None:
            raise GraphRevisionUnavailable(known[2] or "GRAPH_ERROR")
        return known[1]
    try:
        value = (reader or read_from_graph)(kg_env)
    except Exception as error:  # noqa: BLE001 - only a code leaves this function: driver errors can hold addresses
        code = getattr(error, "code", None) or type(error).__name__
        if ttl > 0:
            with _lock:
                _memo[kg_env] = (now + ttl, None, str(code))
        logger.error("rag.cache kg_revision_unavailable code=%s: the cache is not used for this request", code)
        raise GraphRevisionUnavailable(str(code)) from None
    if ttl > 0:
        with _lock:
            _memo[kg_env] = (now + ttl, value, None)
    return value


def kg_cache_part(reader: Optional[Callable[[str], int]] = None) -> Optional[Dict[str, Any]]:
    """The graph's contribution to a key: None when the graph is OFF (every key unchanged); otherwise its settings and its current revision.
    Raises GraphRevisionUnavailable when the graph is on and the revision cannot be read."""
    from app.kg import settings as kg_settings
    try:
        config = kg_settings.load()
    except kg_settings.KgSettingsError:
        return None
    if not config.enabled:
        return None
    part = {name: getattr(config, name) for name in KEY_SETTINGS}
    part["revision"] = graph_revision(config.kg_env, reader)
    return {"kg": part}
