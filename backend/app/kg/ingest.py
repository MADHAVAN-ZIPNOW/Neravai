"""The ingestion run: read chunks, mask, extract, validate, resolve, build payloads, and (only when asked) write to Neo4j. Phase B: small samples only.

Dry-run is the default and never touches Neo4j. A real write needs KG_GRAPH_ENABLED=1 AND write=True, and is capped at MAX_SAMPLE chunks.
The model's raw replies are cached in the work folder (keyed by chunk, content hash and extractor version), so the write that follows a dry
run uses exactly the extractions that were reviewed, and a re-run does not call the model again. The work folder holds client text: keep it
outside the repository."""
import json
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.kg import settings as kg_settings
from app.kg.claude_extractor import ExtractionFailed
from app.kg.graphstore import driver as graph_driver
from app.kg.graphstore import schema, writer
from app.kg.language import detect_language
from app.kg.payload import ChunkPayload, build_chunk_payload, entity_rows
from app.kg.privacy import mask_text
from app.kg.reader import MAX_SAMPLE, SampleError, fetch_chunks, pick_sample, read_candidates
from app.kg.report import ChunkOutcome, IngestReport, bucket
from app.kg.resolve import Resolver
from app.kg.validate import validate
from app.search.access import UNRESTRICTED, AccessScope
from app.services import cache_hooks

SLUG = re.compile(r"[^A-Za-z0-9_.-]+")


class IngestRefused(Exception):
    """The run was not allowed to start. `code` is an ERROR_CODE (never data)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Ingestor:
    def __init__(self, conn: Any, extractor: Any, work_dir: Optional[Path] = None, driver: Any = None,
                 clock: Callable[[], str] = _now) -> None:
        self.conn, self.extractor, self.driver, self.clock = conn, extractor, driver, clock
        self.work_dir = Path(work_dir) if work_dir else None
        self.reviewable: List[Dict[str, Any]] = []     # names and quotes for a human to review; local only, never part of the report

    # ---- the extraction cache -------------------------------------------------------------------------------------------------------
    def _cache_path(self, chunk_id: int, content_hash: str) -> Optional[Path]:
        if self.work_dir is None:
            return None
        folder = self.work_dir / "cache"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{chunk_id}_{content_hash[:16]}_{SLUG.sub('_', self.extractor.version)}.json"

    def _extract(self, chunk_id: int, content_hash: str, masked: str, language: str) -> tuple:
        path = self._cache_path(chunk_id, content_hash)
        if path is not None and path.exists():
            return json.loads(path.read_text(encoding="utf-8")), True
        raw = self.extractor.extract(masked, language)
        if path is not None:
            path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        return raw, False

    # ---- the run --------------------------------------------------------------------------------------------------------------------
    def run(self, sample_size: int = 12, write: bool = False, scope: AccessScope = UNRESTRICTED, chunk_ids: Optional[List[int]] = None,
            resolver: Optional[Resolver] = None, cap: int = MAX_SAMPLE) -> IngestReport:
        config = kg_settings.load()
        if sample_size < 1 or sample_size > cap:
            raise SampleError(f"sample size must be between 1 and {cap} (use the full-corpus mode for more)")
        if write and not config.graph_enabled:
            raise IngestRefused("GRAPH_WRITE_DISABLED")           # KG_GRAPH_ENABLED is off: a real write is not allowed
        report = IngestReport("write" if write else "dry-run", config.kg_env, self.extractor.version, sample_size)

        candidates, stats = read_candidates(self.conn, scope)
        report.chunks_read, report.chunks_visible, report.chunks_eligible = stats.live_total, stats.visible, stats.eligible
        report.chunks_skipped, report.access_denied_chunks = dict(stats.skipped), stats.access_denied
        if chunk_ids:
            eligible = {c.chunk_id for c in candidates}
            wanted = [i for i in chunk_ids if i in eligible][:cap]
            report.chunks_skipped["REQUESTED_NOT_ELIGIBLE"] = len(set(chunk_ids)) - len(wanted)
        else:
            wanted = [c.chunk_id for c in pick_sample(candidates, sample_size)]
        rows = fetch_chunks(self.conn, wanted, scope)
        report.chunks_selected = len(rows)

        resolver = resolver or Resolver(config.kg_env)
        payloads: List[ChunkPayload] = []
        entity_conf: Counter = Counter()
        relation_conf: Counter = Counter()
        labels: Counter = Counter()
        rel_types: Counter = Counter()
        now = self.clock()
        for row in rows:
            language = detect_language(row.content)
            masked, hidden = mask_text(row.content)
            outcome = ChunkOutcome(row.chunk_id, row.document_id, language, "extracted", pii_masked=hidden)
            try:
                raw, cached = self._extract(row.chunk_id, row.content_hash, masked, language)
            except ExtractionFailed as error:
                outcome.status, outcome.failure_code = "extraction_failed", error.code
                report.outcomes.append(outcome)
                continue
            outcome.from_cache = cached
            validated = validate(raw, masked)
            payload = build_chunk_payload(row.chunk_id, row.document_id, row.content_hash, language, row.access, validated, resolver,
                                          self.extractor.version, now)
            payloads.append(payload)
            by_id = {e.local_id: e.surface for e in validated.entities}
            self.reviewable.append({
                "chunk_id": row.chunk_id, "language": language,
                "entities": [{"label": e.label, "name": e.surface, "confidence": e.confidence, "uncertain": e.uncertain} for e in validated.entities],
                "relationships": [{"type": r.type, "source": by_id[r.source], "target": by_id.get(r.target, "CHUNK") if r.target else "CHUNK",
                                   "quote": r.quote, "confidence": r.confidence, "uncertain": r.uncertain} for r in validated.relationships],
                "rejected": dict(validated.rejected)})
            outcome.entities, outcome.relationships = len(validated.entities), len(validated.relationships)
            outcome.rejected = dict(validated.rejected)
            confidences = [e.confidence for e in validated.entities] + [r.confidence for r in validated.relationships]
            outcome.uncertain = sum(1 for e in validated.entities if e.uncertain) + sum(1 for r in validated.relationships if r.uncertain)
            outcome.mean_confidence = round(statistics.fmean(confidences), 3) if confidences else 0.0
            entity_conf.update(bucket(e.confidence) for e in validated.entities)
            relation_conf.update(bucket(r.confidence) for r in validated.relationships)
            labels.update(e.label for e in validated.entities)
            rel_types.update(r.type for r in validated.relationships)
            report.outcomes.append(outcome)

        report.entity_mentions = sum(e.mentions for e in resolver.entities.values())
        report.entities_unique = len(resolver.entities)
        report.duplicate_mentions_merged = report.entity_mentions - report.entities_unique
        report.merges = dict(resolver.merged)
        report.conflicts = [vars(c) for c in resolver.conflicts]
        report.relationships = sum(1 for p in payloads for e in p.edges if e.type not in ("CONTAINS", "MENTIONED_IN"))
        report.confidence_entities, report.confidence_relationships = dict(entity_conf), dict(relation_conf)
        report.entities_by_label, report.relationships_by_type = dict(labels), dict(rel_types)

        if write and payloads:
            self._write(report, payloads, resolver, config.kg_env, now)
        return report

    def _write(self, report: IngestReport, payloads: List[ChunkPayload], resolver: Resolver, kg_env: str, now: str) -> None:
        """Write in batches of at most MAX_BATCH_CHUNKS, one atomic transaction each. The first failing batch stops the run and is reported;
        batches before it are complete and stay (re-running is safe: every write is an idempotent upsert by deterministic id)."""
        version = self.extractor.version
        totals: Counter = Counter()
        try:
            with graph_driver.session(self.driver) as session:
                schema.ensure_schema(session)
                schema.record_version(session, kg_env, now)
                for number, start in enumerate(range(0, len(payloads), writer.MAX_BATCH_CHUNKS), start=1):
                    batch = payloads[start:start + writer.MAX_BATCH_CHUNKS]
                    try:
                        counts = writer.write_batch(session, batch, entity_rows(resolver, {e for p in batch for e in p.entity_ids}, version, now), kg_env)
                    except writer.IngestError as error:
                        report.errors.append(error.code)
                        report.batches.append({"batch": number, "status": "failed", "code": error.code})
                        break
                    report.batches.append({"batch": number, "status": "committed", **counts})
                    totals.update(counts)
                    if counts.get("graph_changed"):   # committed AND really changed: drop the cached answers that depend on these documents (never raises)
                        cache_hooks.graph_changed(sorted({p.document_id for p in batch}))
        except graph_driver.GraphUnavailable as error:
            report.errors.append(error.code)
            report.batches.append({"batch": len(report.batches) + 1, "status": "failed", "code": error.code})
        totals["entities_already_in_graph"] = max(0, totals["entities_in_batch"] - totals["entity_nodes_created"])
        report.written = dict(totals)
