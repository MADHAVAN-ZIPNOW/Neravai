"""Ingestion benchmark: measure throughput for a fixed sample, before and after each optimisation.

Run inside the api container (it needs the database):

  # read-only: throughput of jobs that finished in a period, or of specific jobs
  docker compose exec api python -m app.tools.benchmark_ingest report --since "2 hours"
  docker compose exec api python -m app.tools.benchmark_ingest report --job-ids 101,102,103

  # re-run a fixed sample through the pipeline (dry run unless --confirm), then print its throughput
  docker compose exec api python -m app.tools.benchmark_ingest run --scanned 5 --native 5 --label baseline
  docker compose exec api python -m app.tools.benchmark_ingest run --document-ids 4,9,12 --label after-bulk-write --confirm

`run` uses the normal "reprocess document" action (the same as the dashboard button): each document is re-read from
the EXTRACTING stage, the new chunks are staged and swapped in only after the acceptance checks pass, so the live
index is never left half-written. Stages before EXTRACTING (validate, convert, duplicate check) are not measured.
Use the same document ids for every run so the numbers are comparable.
"""
import argparse
import json
import time
from typing import List, Optional

from app.db.connection import db
from app.services.job_actions import reprocess_document
from app.db.jobs_repo import TERMINAL_STATUSES

ACTOR = "benchmark"
POLL_SECONDS = 10


def pick_sample(conn, scanned: int, native: int) -> List[int]:
    """Lowest document ids with OCR pages (scanned) and without (native text): stable between runs."""
    base = ("SELECT d.id FROM documents d JOIN document_versions v ON v.id = d.active_version_id "
            "WHERE {cond} ORDER BY d.id LIMIT %s")
    has_ocr = "EXISTS (SELECT 1 FROM document_pages p WHERE p.document_version_id = v.id AND p.extraction_method = 'ocr')"
    ids = [r["id"] for r in conn.execute(base.format(cond=has_ocr), (scanned,)).fetchall()]
    ids += [r["id"] for r in conn.execute(base.format(cond=f"NOT {has_ocr}"), (native,)).fetchall()]
    return ids


def stage_rows(conn, job_ids: List[int]) -> list:
    return conn.execute(
        "SELECT stage, count(*) FILTER (WHERE status = 'DONE' AND duration_ms IS NOT NULL) AS runs, "
        "round((avg(duration_ms) FILTER (WHERE status = 'DONE'))::numeric / 1000, 2) AS avg_s, "
        "round((percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) FILTER (WHERE status = 'DONE'))::numeric / 1000, 2) AS p50_s, "
        "round((percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) FILTER (WHERE status = 'DONE'))::numeric / 1000, 2) AS p95_s, "
        "round((coalesce(sum(duration_ms) FILTER (WHERE status = 'DONE'), 0))::numeric / 60000, 2) AS total_min, "
        "count(*) FILTER (WHERE status = 'FAILED') AS failures "
        "FROM job_events WHERE job_id = ANY(%s) GROUP BY stage "
        "ORDER BY sum(duration_ms) FILTER (WHERE status = 'DONE') DESC NULLS LAST", (job_ids,)).fetchall()


def totals(conn, job_ids: List[int]) -> dict:
    row = conn.execute(
        "SELECT count(*) AS jobs, count(*) FILTER (WHERE j.status IN ('COMPLETED','COMPLETED_WITH_WARNINGS')) AS ok, "
        "coalesce(sum(v.page_count), 0) AS pages, "
        "coalesce(sum((SELECT count(*) FROM document_chunks c WHERE c.document_version_id = j.document_version_id)), 0) AS chunks, "
        "coalesce(sum((SELECT count(c.embedding) FROM document_chunks c WHERE c.document_version_id = j.document_version_id)), 0) AS embeddings, "
        "extract(epoch FROM max(j.completed_at) - min(j.created_at)) / 60.0 AS wall_min "
        "FROM ingestion_jobs j LEFT JOIN document_versions v ON v.id = j.document_version_id WHERE j.id = ANY(%s)",
        (job_ids,)).fetchone()
    wall = float(row["wall_min"] or 0)
    per_min = lambda n: round(float(n) / wall, 2) if wall else None  # noqa: E731
    return {"jobs": row["jobs"], "completed": row["ok"], "pages": int(row["pages"]), "chunks": int(row["chunks"]),
            "embeddings": int(row["embeddings"]), "wall_minutes": round(wall, 2),
            "docs_per_min": per_min(row["ok"]), "pages_per_min": per_min(row["pages"]),
            "chunks_per_min": per_min(row["chunks"]), "embeddings_per_min": per_min(row["embeddings"])}


def jobs_since(conn, since: str) -> List[int]:
    rows = conn.execute(
        "SELECT id FROM ingestion_jobs WHERE completed_at >= now() - %s::interval "
        "AND status IN ('COMPLETED','COMPLETED_WITH_WARNINGS') ORDER BY id", (since,)).fetchall()
    return [r["id"] for r in rows]


def print_report(label: str, job_ids: List[int]) -> dict:
    with db() as conn:
        summary = {"label": label, **totals(conn, job_ids)}
        stages = [dict(r, **{k: float(v) for k, v in r.items() if hasattr(v, "quantize")}) for r in stage_rows(conn, job_ids)]
    print(json.dumps(summary, indent=2))
    print(f"{'stage':20} {'runs':>5} {'avg_s':>7} {'p50_s':>7} {'p95_s':>7} {'total_min':>9} {'fail':>5}")
    for row in stages:
        print(f"{row['stage']:20} {row['runs']:>5} {row['avg_s'] or 0:>7} {row['p50_s'] or 0:>7} "
              f"{row['p95_s'] or 0:>7} {row['total_min']:>9} {row['failures']:>5}")
    return summary


def wait_for(job_ids: List[int], timeout_minutes: int) -> bool:
    deadline = time.monotonic() + timeout_minutes * 60
    while time.monotonic() < deadline:
        with db() as conn:
            open_jobs = conn.execute(
                "SELECT count(*) AS n FROM ingestion_jobs WHERE id = ANY(%s) AND NOT (status = ANY(%s))",
                (job_ids, list(TERMINAL_STATUSES))).fetchone()["n"]
        print(f"  {len(job_ids) - open_jobs}/{len(job_ids)} jobs finished", flush=True)
        if not open_jobs:
            return True
        time.sleep(POLL_SECONDS)
    return False


def clear_embedding_cache(document_ids: List[int]) -> int:
    """Delete the Redis-cached vectors of these documents' chunks, so a re-run really runs the model.

    Only a speed cache: vectors are recomputed identically. Without this a re-run of already-ingested files hits the
    cache and the embedding stage looks almost free.
    """
    from app.core.redis_client import get_redis
    from app.pipeline.embed_stage import cache_key, embedding_text

    with db() as conn:
        rows = conn.execute(
            "SELECT c.section_title, c.content FROM document_chunks c JOIN documents d "
            "ON d.active_version_id = c.document_version_id WHERE d.id = ANY(%s)", (document_ids,)).fetchall()
    keys = [cache_key(embedding_text(row)) for row in rows]
    return get_redis().delete(*keys) if keys else 0


def run_sample(args) -> None:
    with db() as conn:
        ids = [int(x) for x in args.document_ids.split(",")] if args.document_ids else pick_sample(conn, args.scanned, args.native)
    print(f"sample documents ({len(ids)}): {','.join(map(str, ids))}  <- pass these as --document-ids next time")
    if not args.confirm:
        print("dry run: nothing started. Add --confirm to re-run these documents through the pipeline.")
        return
    if args.clear_embedding_cache:
        print(f"cleared {clear_embedding_cache(ids)} cached vectors for the sample")
    job_ids = [reprocess_document(document_id, ACTOR) for document_id in ids]
    print(f"started jobs {job_ids}; waiting up to {args.timeout} min")
    if not wait_for(job_ids, args.timeout):
        print("timed out: jobs still running; measure later with:  report --job-ids " + ",".join(map(str, job_ids)))
        return
    print_report(args.label, job_ids)


def main(argv: Optional[list] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="throughput of finished jobs (read-only)")
    report.add_argument("--since", default="24 hours")
    report.add_argument("--job-ids")
    report.add_argument("--label", default="report")
    run = commands.add_parser("run", help="re-run a fixed sample and measure it")
    run.add_argument("--document-ids")
    run.add_argument("--scanned", type=int, default=5)
    run.add_argument("--native", type=int, default=5)
    run.add_argument("--label", default="run")
    run.add_argument("--timeout", type=int, default=120, help="minutes to wait for the jobs")
    run.add_argument("--clear-embedding-cache", action="store_true",
                     help="drop the sample's cached vectors first so embedding is really measured")
    run.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "run":
        run_sample(args)
        return
    with db() as conn:
        job_ids = [int(x) for x in args.job_ids.split(",")] if args.job_ids else jobs_since(conn, args.since)
    if not job_ids:
        print("no finished jobs in that period")
        return
    print_report(args.label, job_ids)


if __name__ == "__main__":
    main()
