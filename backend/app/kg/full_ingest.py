"""Full ingestion of the corpus this database holds: every ELIGIBLE live chunk (usable access metadata, long enough, ACTIVE version, live tag, inside the
ingestion scope), in checkpointed batches, with resume, a Claude call budget and progress tracking.

- Each batch is extracted (masked text only), validated against the chunk text, resolved with ONE resolver for the whole run, and written in its own
  verified transaction (see graphstore/writer.py). After each committed batch the chunk ids are appended to `progress.json`; a re-run skips them, so an
  interrupted run resumes where it stopped and a finished one changes nothing.
- A chunk whose extraction fails is recorded with its code and retried by the next run; it is never written half-done.
- The call budget (KG_CLAUDE_MAX_CALLS, default 300) stops the run cleanly when it is used up: cost is bounded and explicit.
Only the extraction results cached in the work folder and the report leave this module; chunk text never does."""
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.kg import settings as kg_settings
from app.kg.claude_extractor import ExtractionFailed
from app.kg.ingest import IngestRefused, Ingestor
from app.kg.reader import read_candidates
from app.kg.report import IngestReport
from app.kg.resolve import Resolver
from app.search.access import UNRESTRICTED, AccessScope

DEFAULT_BATCH = 5
DEFAULT_MAX_CALLS = 300


class CountingExtractor:
    """Wraps an extractor: counts real calls and refuses (BUDGET_EXHAUSTED) once the budget is used up. Cached chunks never reach it."""

    def __init__(self, inner: Any, max_calls: int) -> None:
        self.inner, self.max_calls, self.calls = inner, max_calls, 0

    @property
    def version(self) -> str:
        return self.inner.version

    def extract(self, masked_text: str, language: str) -> Any:
        if self.calls >= self.max_calls:
            raise ExtractionFailed("BUDGET_EXHAUSTED")
        self.calls += 1
        return self.inner.extract(masked_text, language)


class Progress:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.done: List[int] = []
        self.failed: Dict[str, str] = {}
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self.done, self.failed = list(data.get("done", [])), dict(data.get("failed", {}))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"done": sorted(set(self.done)), "failed": self.failed}), encoding="utf-8")
        tmp.replace(self.path)                                   # atomic: a crash never leaves a half-written checkpoint


def run_full(conn: Any, extractor: Any, work_dir: Path, write: bool, scope: AccessScope = UNRESTRICTED, batch_size: int = DEFAULT_BATCH,
             max_calls: Optional[int] = None, driver: Any = None, log: Any = print) -> IngestReport:
    config = kg_settings.load()
    if write and not config.graph_enabled:
        raise IngestRefused("GRAPH_WRITE_DISABLED")
    budget = max_calls if max_calls is not None else int(os.environ.get("KG_CLAUDE_MAX_CALLS") or DEFAULT_MAX_CALLS)
    counted = CountingExtractor(extractor, budget)
    ingestor = Ingestor(conn, counted, work_dir, driver)
    progress = Progress(Path(work_dir) / "progress.json")
    candidates, stats = read_candidates(conn, scope)
    todo = [c.chunk_id for c in candidates if c.chunk_id not in set(progress.done)]
    resolver = Resolver(config.kg_env)
    total = IngestReport("write" if write else "dry-run", config.kg_env, extractor.version, len(candidates))
    total.chunks_read, total.chunks_visible, total.chunks_eligible = stats.live_total, stats.visible, stats.eligible
    total.chunks_skipped, total.access_denied_chunks = dict(stats.skipped), stats.access_denied
    log(f"full run: {len(candidates)} eligible chunks, {len(progress.done)} already done, {len(todo)} to do, call budget {budget}")
    for start in range(0, len(todo), batch_size):
        batch = todo[start:start + batch_size]
        report = ingestor.run(len(batch), write, scope, batch, resolver, cap=max(batch_size, len(batch)))
        total.outcomes += report.outcomes
        total.batches += report.batches
        total.errors += report.errors
        total.written = {k: total.written.get(k, 0) + v for k, v in report.written.items()}
        committed = write is False or (not report.errors and all(b.get("status") == "committed" for b in report.batches[-1:]))
        for outcome in report.outcomes:
            if outcome.status == "extraction_failed":
                progress.failed[str(outcome.chunk_id)] = outcome.failure_code
            elif committed:
                progress.done.append(outcome.chunk_id)
                progress.failed.pop(str(outcome.chunk_id), None)
        progress.save()
        log(f"batch {start // batch_size + 1}: chunks {batch[0]}..{batch[-1]} -> done {len(set(progress.done))}/{len(candidates)}, failed {len(progress.failed)}, "
            f"calls {counted.calls}/{budget}" + (f", errors {report.errors}" if report.errors else ""))
        if report.errors or any(o.failure_code == "BUDGET_EXHAUSTED" for o in report.outcomes):
            break                                                # stop at the first failing batch or when the budget is spent
    total.chunks_selected = len(total.outcomes)
    total.entity_mentions = sum(e.mentions for e in resolver.entities.values())
    total.entities_unique = len(resolver.entities)
    total.duplicate_mentions_merged = total.entity_mentions - total.entities_unique
    total.merges = dict(resolver.merged)
    total.conflicts = [vars(c) for c in resolver.conflicts]
    total.relationships = sum(o.relationships for o in total.outcomes)
    for outcome in total.outcomes:
        pass
    return total
