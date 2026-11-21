"""python -m app.rag.answer_eval <command>. Prints counts, ids and paths only: never a question, chunk, answer or quote.

  validate  [--dataset PATH | --lawyer PATH]             check a dataset; counts by language, category and expected status
  run       --admin-url URL [--dataset PATH] [--profiles current,cache_on,...] [--question ID ...] [--category C]
            [--model simulated|gemma] [--embedder hash|e5] [--baseline REPORT.json] [--no-probe] [--out STEM]
            throwaway database on that server (never the live one); writes STEM.json and STEM.md
  compare   BASELINE.json CURRENT.json [--out STEM]      regression list; exit code 1 when anything regressed
  compare-profiles REPORT.json BASE_PROFILE PROFILE      one run, two configurations
  approve   REPORT.json --by NAME                          mark a report as the approved baseline
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import List, Optional

from app.rag.answer_eval import loader, report
from app.rag.answer_eval.compare import compare_profiles, compare_runs
from app.rag.answer_eval.corpus import CHUNK_DOCUMENT, DOCUMENT_KEYS
from app.rag.answer_eval.profiles import PROFILES, profile


def _dataset(args):
    if getattr(args, "lawyer", None):
        return loader.load_lawyer_dataset(args.lawyer)
    data = loader.load_dataset(args.dataset or loader.SEED_DATASET)
    if data.origin == "seed":
        loader.check_seed_references(data, DOCUMENT_KEYS, CHUNK_DOCUMENT)
    return data


def cmd_validate(args) -> int:
    data = _dataset(args)
    usable = loader.usable(data)
    print(f"dataset {data.dataset_id} {data.dataset_version} origin={data.origin} hash={loader.dataset_hash(data)}: "
          f"{len(data.questions)} questions, {len(usable)} usable")
    for name, values in (("language", [q.language for q in usable]), ("expected_status", [q.expected_status for q in usable]),
                         ("category", [c for q in usable for c in q.categories])):
        print(f"  {name}: " + ", ".join(f"{k}={v}" for k, v in sorted(Counter(values).items())))
    return 0


def cmd_run(args) -> int:
    from app.rag.answer_eval.harness import refuse_lawyer_run, run_seed
    data = _dataset(args)
    refusal = refuse_lawyer_run(data.origin)
    if refusal:
        print(refusal)
        return 2
    questions = loader.select(loader.usable(data), args.question or (), args.category)
    provider = {"llm_provider": "claude"} if args.model == "claude" else None  # Claude only ever sees the INVENTED seed corpus here
    profiles = [profile(name, provider) for name in args.profiles.split(",") if name]
    records, sensitive, facts = run_seed(args.admin_url, questions, profiles, args.embedder, args.model, probe=not args.no_probe)
    level = ("seed-corpus smoke evaluation (invented documents and questions, author labels): NOT a lawyer-approved evaluation"
             if data.origin == "seed" else "lawyer-approved questions")
    meta = {"dataset_id": data.dataset_id, "dataset_version": data.dataset_version, "dataset_hash": loader.dataset_hash(data), "origin": data.origin,
            "level": level, "profiles": report.profile_meta(profiles), "questions": len(questions), **facts}
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8")) if args.baseline else None
    built = report.build(records, meta, baseline)
    paths = report.write(built, Path(args.out), sensitive)
    s = built["summary"]
    print(f"{s['runs']} fresh runs, {s['passed']} passed, {s['failed']} failed, security failures {built['security']['total_failures']}; "
          f"wrote {paths[0]} and {paths[1]}")
    return 1 if built.get("regression", {}).get("regressed") else 0


def cmd_compare(args) -> int:
    base, current = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.baseline, args.current))
    result = compare_runs(base, current)
    if args.out:
        stem = Path(args.out)
        stem.parent.mkdir(parents=True, exist_ok=True)
        stem.with_suffix(".json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        stem.with_suffix(".md").write_text(report.regression_markdown(result), encoding="utf-8")
    print(f"regressed={result['regressed']} regressions={len(result['regressions'])} security_failures={len(result['security_failures'])} "
          f"by_area={json.dumps(result['by_area'])} baseline_approved={result['baseline_approved']}")
    return 1 if result["regressed"] else 0


def cmd_compare_profiles(args) -> int:
    result = compare_profiles(json.loads(Path(args.report).read_text(encoding="utf-8")), args.base_profile, args.profile)
    print(f"{args.profile} against {args.base_profile}: regressed={result['regressed']} by_area={json.dumps(result['by_area'])}")
    return 1 if result["regressed"] else 0


def cmd_approve(args) -> int:
    path = Path(args.report)
    approved = report.approve(json.loads(path.read_text(encoding="utf-8")), args.by)
    path.write_text(json.dumps(approved, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"approved {path.name} by the named reviewer")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.rag.answer_eval", description="A7 answer evaluation")
    sub = p.add_subparsers(dest="command", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--dataset")
    v.add_argument("--lawyer")
    r = sub.add_parser("run")
    r.add_argument("--admin-url", required=True)
    r.add_argument("--dataset")
    r.add_argument("--lawyer", help="refused: lawyer datasets are validated and imported, not run (see docs/rag-evaluation.md)")
    r.add_argument("--profiles", default="current")
    r.add_argument("--question", action="append")
    r.add_argument("--category")
    r.add_argument("--model", choices=("simulated", "gemma", "claude"), default="simulated")
    r.add_argument("--embedder", choices=("hash", "e5"), default="hash")
    r.add_argument("--baseline")
    r.add_argument("--no-probe", action="store_true")
    r.add_argument("--out", default="../docs/reports/answer-eval/latest")
    c = sub.add_parser("compare")
    c.add_argument("baseline")
    c.add_argument("current")
    c.add_argument("--out")
    cp = sub.add_parser("compare-profiles")
    cp.add_argument("report")
    cp.add_argument("base_profile")
    cp.add_argument("profile")
    a = sub.add_parser("approve")
    a.add_argument("report")
    a.add_argument("--by", required=True)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    if getattr(args, "profiles", None):
        unknown = [n for n in args.profiles.split(",") if n and n not in PROFILES]
        if unknown:
            print(f"unknown profiles {unknown}; known: {', '.join(PROFILES)}")
            return 2
    try:
        return {"validate": cmd_validate, "run": cmd_run, "compare": cmd_compare, "compare-profiles": cmd_compare_profiles,
                "approve": cmd_approve}[args.command](args)
    except (loader.DatasetError, report.ReportLeak) as error:
        print(f"{type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
