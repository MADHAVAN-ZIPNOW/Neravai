"""Automatic KG ingestion of NEW chunks: a background loop inside the API process (KG_AUTO_INGEST=1; OFF by default).

A document uploaded after the loop starts is chunked, embedded and indexed by the normal pipeline (BM25 and dense search work at once). This loop then
finds the new chunks that are not in the graph yet and runs the SAME ingestion as the command line: mask identifiers, Claude extraction, validation
against the text, entity resolution, a verified Neo4j write. Nothing in the upload pipeline is touched or slowed: if the graph, Neo4j or Claude is
unavailable, the document is simply searchable by RAG only and the loop tries again on its next round.

Safeguards: only chunks created AFTER the loop started (it never works through older, paused backlog); at most BATCH chunks a round; a Claude-call
budget per hour (KG_AUTO_MAX_CALLS_PER_HOUR, default 200); a chunk whose extraction fails 3 times is left alone; every error is reduced to a code;
nothing about a chunk's text is logged. Needs KG_GRAPH_ENABLED=1, a reachable Neo4j and the Claude login (CLAUDE_CODE_OAUTH_TOKEN)."""
import logging
import os
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from app.core.claude_subscription import token_ready
from app.db.connection import db
from app.kg import settings as kg_settings
from app.kg.claude_extractor import ClaudeExtractor
from app.kg.graphstore import driver as graph_driver
from app.kg.ingest import Ingestor
from app.kg.reader import read_candidates
from app.search.access import UNRESTRICTED

log = logging.getLogger("kg.auto")
BATCH = 5
MAX_FAILURES = 3
ON = ("1", "true", "yes", "on")


def enabled() -> bool:
    return (os.environ.get("KG_AUTO_INGEST") or "").strip().lower() in ON


def graph_chunk_ids(kg_env: str, driver: Any = None) -> set:
    with graph_driver.session(driver) as session:
        return {row["id"] for row in session.run("MATCH (c:Chunk) WHERE c.kg_env = $env RETURN c.chunk_id AS id", {"env": kg_env})}


def pending_chunk_ids(conn: Any, since: datetime, kg_env: str, driver: Any = None, skip: Optional[set] = None, limit: int = BATCH) -> List[int]:
    """Eligible live chunks created after `since` that are not in the graph yet, oldest first."""
    candidates, _stats = read_candidates(conn, UNRESTRICTED)
    new_ids = {row["id"] for row in conn.execute("SELECT id FROM document_chunks WHERE created_at > %(since)s", {"since": since}).fetchall()}
    done = graph_chunk_ids(kg_env, driver)
    todo = sorted(c.chunk_id for c in candidates if c.chunk_id in new_ids and c.chunk_id not in done and c.chunk_id not in (skip or set()))
    return todo[:limit]


class AutoIngestor:
    def __init__(self, extractor: Any = None, driver: Any = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.extractor, self.driver, self.clock = extractor, driver, clock
        self.since = datetime.now(timezone.utc)
        self.failures: Counter = Counter()
        self.calls: List[float] = []              # times of recent Claude calls, for the hourly budget
        self.ingested = 0

    def budget_left(self) -> int:
        limit = int(os.environ.get("KG_AUTO_MAX_CALLS_PER_HOUR") or 200)
        now = self.clock()
        self.calls = [t for t in self.calls if now - t < 3600]
        return max(0, limit - len(self.calls))

    def run_once(self) -> Dict[str, int]:
        config = kg_settings.load()
        room = min(BATCH, self.budget_left())
        if room <= 0:
            return {"skipped_budget": 1}
        with db() as conn:
            ids = pending_chunk_ids(conn, self.since, config.kg_env, self.driver, {i for i, n in self.failures.items() if n >= MAX_FAILURES}, room)
            if not ids:
                return {"pending": 0}
            self.calls += [self.clock()] * len(ids)
            report = Ingestor(conn, self.extractor or ClaudeExtractor(), None, self.driver).run(len(ids), True, UNRESTRICTED, ids, cap=BATCH)
        failed = [o.chunk_id for o in report.outcomes if o.status == "extraction_failed"]
        for chunk_id in failed:
            self.failures[chunk_id] += 1
        written = report.written.get("edges_created", 0) if not report.errors else 0
        self.ingested += len(ids) - len(failed) if not report.errors else 0
        log.info("kg.auto chunks=%d extraction_failed=%d graph_errors=%s edges_written=%d", len(ids), len(failed), ",".join(report.errors) or "-", written)
        return {"chunks": len(ids), "extraction_failed": len(failed), "graph_errors": len(report.errors)}


def start(interval_s: Optional[float] = None) -> Optional[threading.Thread]:
    """Start the background loop if KG_AUTO_INGEST=1 and everything it needs is in place; otherwise do nothing (and say why in one log line)."""
    if not enabled():
        return None
    try:
        config = kg_settings.load()
    except kg_settings.KgSettingsError:
        log.warning("kg.auto not started: invalid KG settings")
        return None
    if not (config.graph_enabled and token_ready()):
        log.warning("kg.auto not started: needs KG_GRAPH_ENABLED=1 and the Claude login (graph_enabled=%s claude=%s)", config.graph_enabled, token_ready())
        return None
    wait = interval_s or float(os.environ.get("KG_AUTO_INTERVAL_S") or 20)
    worker = AutoIngestor()

    def loop() -> None:
        log.info("kg.auto started: new chunks are added to the graph (interval %.0fs)", wait)
        while True:
            try:
                worker.run_once()
            except Exception as error:  # noqa: BLE001 - never let the loop die; only the exception type is kept
                log.warning("kg.auto round failed error=%s", type(error).__name__)
            time.sleep(wait)

    thread = threading.Thread(target=loop, name="kg-auto-ingest", daemon=True)
    thread.start()
    return thread
