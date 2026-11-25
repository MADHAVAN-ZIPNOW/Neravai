"""Command line for the Phase B ingestion sample.

    python -m app.kg.ingest_cli --work-dir /work                           # DRY RUN (default) on the 12 approved chunks: extracts, validates; writes no graph
    python -m app.kg.ingest_cli --work-dir /work --write                   # real dev write of the same 12: needs KG_GRAPH_ENABLED=1 and a running Neo4j
    python -m app.kg.ingest_cli --inspect                                  # only report how many live chunks have usable access metadata
    python -m app.kg.ingest_cli --select-only --sample 12                  # show WHICH chunks would be used (ids, languages, masking counts); no Claude, no text

Claude extraction is limited to APPROVED_CLAUDE_CHUNKS (12 chunks); any other chunk id is refused until a new approval. --sample only affects --select-only. The work folder receives report.json, report.md and extractions_local.json; the last one
holds names and quotes from client documents, so keep the folder out of the repository. The printed summary has counts only."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import List, Optional

from app.db.connection import db
from app.kg.claude_extractor import ClaudeExtractor
from app.kg.ingest import IngestRefused, Ingestor
from app.kg.language import detect_language
from app.kg.privacy import mask_text
from app.kg.reader import MAX_SAMPLE, SampleError, fetch_chunks, pick_sample, read_candidates
from app.kg.settings import KgSettingsError
from app.search.access import UNRESTRICTED, AccessScope


# The ONLY chunks approved for Claude extraction (owner decision: exactly this 12-chunk preview sample, masked text only). Extending this list
# needs a new approval; the run refuses any other chunk id.
APPROVED_CLAUDE_CHUNKS = (17, 30, 48, 63, 83, 161, 173, 202, 222, 230, 234, 251)


class NotApproved(ValueError):
    code = "CHUNK_NOT_APPROVED"


def approved_chunk_ids(requested: Optional[List[int]]) -> List[int]:
    """No request means the approved sample; a request must stay inside it."""
    if not requested:
        return list(APPROVED_CLAUDE_CHUNKS)
    outside = sorted(set(requested) - set(APPROVED_CLAUDE_CHUNKS))
    if outside:
        raise NotApproved("these chunks are not approved for Claude extraction (a new approval is needed)")
    return sorted(set(requested))


def scope_from(folders: Optional[List[str]]) -> AccessScope:
    clean = tuple(sorted({f.strip().lower().replace("\\", "/").strip("/") for f in folders or [] if f.strip()}))
    return AccessScope(folders=clean) if clean else UNRESTRICTED


def select_preview(conn, sample: int, scope: AccessScope) -> dict:
    """The sample that a run would use, described by ids and counts only (no chunk text, names or metadata values)."""
    candidates, stats = read_candidates(conn, scope)
    chosen = pick_sample(candidates, sample)
    rows = {row.chunk_id: row for row in fetch_chunks(conn, [c.chunk_id for c in chosen], scope)}
    chunks = []
    for candidate in chosen:
        row = rows.get(candidate.chunk_id)
        if row is None:
            continue
        chunks.append({"chunk_id": row.chunk_id, "document_id": row.document_id, "language": detect_language(row.content),
                       "metadata_language": candidate.stratum, "chars": len(row.content), "cites_a_provision": candidate.has_cue,
                       "identifiers_masked": mask_text(row.content)[1], "access_scope_kind": row.access.access_scope.split(":")[0]})
    return {"live_chunks": stats.live_total, "eligible": stats.eligible, "skipped": dict(stats.skipped),
            "sample": {"size": len(chunks), "by_language": dict(Counter(c["language"] for c in chunks)),
                       "documents": len({c["document_id"] for c in chunks}), "identifiers_masked_total": sum(c["identifiers_masked"] for c in chunks)},
            "chunks": chunks}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.kg.ingest_cli")
    parser.add_argument("--sample", type=int, default=12, help=f"chunks to use (1-{MAX_SAMPLE})")
    parser.add_argument("--write", action="store_true", help="really write to Neo4j (default is a dry run)")
    parser.add_argument("--inspect", action="store_true", help="only count chunks with usable access metadata")
    parser.add_argument("--full", action="store_true", help="every eligible live chunk, in checkpointed batches (resumes; needs --work-dir)")
    parser.add_argument("--verify", action="store_true", help="validate the graph against the source chunks (read-only)")
    parser.add_argument("--max-calls", type=int, default=None, help="Claude call budget for a --full run (default KG_CLAUDE_MAX_CALLS or 300)")
    parser.add_argument("--batch-size", type=int, default=5, help="chunks per transaction in a --full run (at most 5)")
    parser.add_argument("--select-only", action="store_true", help="show the sample (ids, languages, identifiers masked) without calling Claude")
    parser.add_argument("--work-dir", default=None, help="folder for the extraction cache and the reports (outside the repository)")
    parser.add_argument("--folder", action="append", help="limit the ingestion scope to this folder (repeatable); default is unrestricted (operator)")
    parser.add_argument("--chunk-id", type=int, action="append", help="use these chunk ids instead of a sample (repeatable, still capped)")
    args = parser.parse_args(argv)
    scope = scope_from(args.folder)
    try:
        with db() as conn:
            if args.inspect:
                _candidates, stats = read_candidates(conn, scope)
                print(json.dumps({"live_chunks": stats.live_total, "visible": stats.visible, "access_denied": stats.access_denied,
                                  "eligible": stats.eligible, "skipped": dict(stats.skipped)}, indent=2))
                return 0
            if args.verify:
                from app.kg.verify import verify_graph
                result = verify_graph(conn)
                print(json.dumps(result, indent=2))
                return 0 if result["ok"] else 1
            if args.full:
                if not args.work_dir:
                    print(json.dumps({"refused": "WORK_DIR_REQUIRED"}))
                    return 2
                from app.kg.full_ingest import run_full
                full = run_full(conn, ClaudeExtractor(), Path(args.work_dir), args.write, scope, min(max(args.batch_size, 1), 5), args.max_calls)
                folder = Path(args.work_dir)
                (folder / "report_full.json").write_text(json.dumps(full.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
                (folder / "report_full.md").write_text(full.to_markdown(), encoding="utf-8")
                print(full.to_markdown())
                return 1 if full.errors or full.failures() else 0
            if args.select_only:
                print(json.dumps(select_preview(conn, args.sample, scope), indent=2))
                return 0
            extractor = ClaudeExtractor()
            ingestor = Ingestor(conn, extractor, Path(args.work_dir) if args.work_dir else None)
            report = ingestor.run(len(approved_chunk_ids(args.chunk_id)), args.write, scope, approved_chunk_ids(args.chunk_id))
    except (SampleError, IngestRefused, KgSettingsError, NotApproved) as error:
        print(json.dumps({"refused": getattr(error, "code", "INVALID"), "message": str(error)[:200]}))
        return 2
    data = report.to_dict()
    if args.work_dir:
        folder = Path(args.work_dir)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        (folder / "report.md").write_text(report.to_markdown(), encoding="utf-8")
        (folder / "extractions_local.json").write_text(json.dumps(ingestor.reviewable, indent=2, ensure_ascii=False), encoding="utf-8")
    print(report.to_markdown())
    return 1 if report.errors or data["extraction_failure_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
