"""python -m app.rag.eval <command>. Prints counts, paths and numbers only: never a question, a chunk or a document name."""
import argparse
import json
import logging
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import List, Optional

from app.db.chunks_repo import live_tag
from app.db.connection import db
from app.rag.eval import compare, draft, report, review, selftest, store
from app.rag.eval.backend import PostgresBackend
from app.rag.eval.golden import dataset_hash
from app.rag.eval.runner import EvalRunner
from app.rag.eval.settings import EvalSettings


def git_commit() -> Optional[str]:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def write_reports(rep: dict, name: str, settings: EvalSettings) -> List[str]:
    os.makedirs(settings.report_dir, exist_ok=True)
    paths = []
    for suffix, content in (("json", store.dumps(rep)), ("md", report.render_markdown(rep))):
        path = os.path.join(settings.report_dir, f"{name}.{suffix}")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        paths.append(path)
    return paths


def cmd_run(args) -> int:
    settings = EvalSettings.from_env()
    with db() as conn:
        questions = store.load_questions(conn, statuses=["approved"], ids=args.ids or None)
        if not questions:
            print("no approved questions: nothing to evaluate (lawyer review comes first)")
            return 1
        results = EvalRunner(conn, PostgresBackend(conn), settings).run(questions)
        meta = {"label": args.label, "dataset_hash": dataset_hash(questions), "embedding_tag": live_tag(), "git_commit": git_commit(),
                "started_at": datetime.now(timezone.utc).isoformat()}
        rep = report.build_report(results, meta, settings)
        run_id = store.save_run(conn, rep, report.result_rows(results))
    paths = write_reports(rep, args.label or f"run-{run_id}", settings)
    print(f"run {run_id}: {rep['run']['n_questions']} questions evaluated, {rep['run']['n_excluded']} excluded")
    if rep["run"]["banner"]:
        print(f"NOTE: {rep['run']['banner']}")
    print("reports:", *paths)
    return 0


def cmd_report(args) -> int:
    with db() as conn:
        rep = store.load_run(conn, args.run)
    if not rep:
        print("no stored run")
        return 1
    print(report.render_markdown(rep))
    return 0


def cmd_compare(args) -> int:
    with db() as conn:
        current = store.load_run(conn, args.current)
        previous = store.load_run(conn, args.previous) if args.previous else (store.previous_run(conn, current["run"]["id"]) if current else None)
    if not current or not previous:
        print("need two stored runs to compare")
        return 1
    result = compare.compare_reports(current, previous, EvalSettings.from_env())
    print(compare.render_comparison(result))
    return result["exit_code"]


def cmd_draft(args) -> int:
    with db() as conn:
        drafts = draft.draft_candidates(conn, {"english": args.english, "tamil": args.tamil, "mixed": args.mixed}, args.seed)
        for question in drafts:
            store.save_question(conn, question, created_by="draft-tool")
    print(f"{len(drafts)} draft questions saved (status draft, none approved): {dict(Counter(q.language for q in drafts))}")
    return 0


def cmd_export(args) -> int:
    with db() as conn:
        questions = store.load_questions(conn, statuses=args.status.split(","))
    print(f"{review.export_review(questions, args.out)} questions exported to {args.out} (the file holds client text: keep it on this PC)")
    return 0


def cmd_import(args) -> int:
    parsed = review.parse_review(args.file)
    for error in parsed.errors:
        print("problem:", error)
    if parsed.errors and not args.partial:
        print("nothing saved: fix the problems above, or use --partial to save the valid rows only")
        return 1
    with db() as conn:
        counts = review.apply_review(conn, parsed)
    print(f"saved: {counts}; rows with no decision yet: {parsed.skipped}; problems: {len(parsed.errors)}")
    return 0


def cmd_list(_args) -> int:
    with db() as conn:
        rows = conn.execute("SELECT review_status, language, count(*) AS n FROM eval_questions GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
    for row in rows:
        print(f"{row['review_status']:15s} {row['language']:8s} {row['n']}")
    approved = sum(r["n"] for r in rows if r["review_status"] == "approved")
    print(f"approved total: {approved} (gates: 15 before M3 ends, 30 before the reranker default, 100 before release gates)")
    return 0


def cmd_ci(_args) -> int:
    ok, messages = selftest.run_selftest()
    print(*messages, sep="\n")
    return 0 if ok else 1


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.rag.eval", description="Offline retrieval evaluation.")
    sub = p.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="evaluate the approved golden questions")
    run.add_argument("--label")
    run.add_argument("--ids", nargs="*")
    run.set_defaults(func=cmd_run)
    rep = sub.add_parser("report", help="print a stored run as Markdown")
    rep.add_argument("--run", default="latest")
    rep.set_defaults(func=cmd_report)
    cmp_ = sub.add_parser("compare", help="compare a run with the previous one; exit code 1 only when the gate is active and something regressed")
    cmp_.add_argument("--current", default="latest")
    cmp_.add_argument("--previous")
    cmp_.set_defaults(func=cmd_compare)
    dr = sub.add_parser("draft", help="draft candidate questions with proposed evidence (status draft)")
    dr.add_argument("--english", type=int, default=20)
    dr.add_argument("--tamil", type=int, default=20)
    dr.add_argument("--mixed", type=int, default=5)
    dr.add_argument("--seed", type=int, default=11)
    dr.set_defaults(func=cmd_draft)
    ex = sub.add_parser("export-review", help="write an Excel sheet for the lawyers")
    ex.add_argument("--out", required=True)
    ex.add_argument("--status", default="draft,needs_revision")
    ex.set_defaults(func=cmd_export)
    im = sub.add_parser("import-review", help="read the reviewed Excel sheet")
    im.add_argument("file")
    im.add_argument("--partial", action="store_true", help="save the valid rows even if other rows have problems")
    im.set_defaults(func=cmd_import)
    sub.add_parser("list", help="count questions by status and language").set_defaults(func=cmd_list)
    sub.add_parser("ci", help="self-test of the harness on a synthetic fixture (no database)").set_defaults(func=cmd_ci)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
