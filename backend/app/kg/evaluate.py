"""KG OFF vs KG ON evaluation on the real corpus in this database, through the REAL RAG retrieval and fusion path (planner, orchestrator with dense and BM25,
FusionStage). Only retrieval-level metrics are measured here; answer-level ones (faithfulness, citation validity, grounding, conflicts, refusals) need a
generating model and are measured separately (see evaluate_answers in this module's docstring of the report).

Gold chunks come from TEXT matching over every live chunk (a regular expression per question), independent of the knowledge graph, so the graph is not
graded on its own extraction. Questions with no gold are 'no-evidence' or 'should not help' cases: there the graph must return nothing or change nothing.
Configurations: OFF; ON-FAST; ON-STANDARD; ON-DEEP; plus fusion-weight variants of STANDARD. Each is run `runs` times (latency varies; results are
deterministic). Reports hold counts, ids and metrics only (no chunk text).

    python -m app.kg.evaluate --runs 3 --out /work
"""
import argparse
import json
import os
import re
import statistics
import time
from typing import Any, Dict, List, Optional, Tuple

from app.db.connection import db
from app.kg import metrics as kg_metrics
from app.rag.models import RagContext, RagRequest, UserScope
from app.rag.retrieval.fusion_stage import FusionStage
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
from app.rag.retrieval.planner import SimplePlanner
from app.rag.retrieval.stages import RetrievalStage  # noqa: F401 - imported to make sure the stage modules load
from app.rag.settings import RagSettings
from app.search.access import UNRESTRICTED, AccessScope
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK, live_params

TOP_K = 10
CONTEXT_K = 5

# (id, category, question, gold regex over chunk text or None, scope: None | "folder_of_chunk_48")
QUESTIONS: List[Tuple[str, str, str, Optional[str], Optional[str]]] = [
    ("S1", "simple", "Which section of the Hindu Marriage Act is the divorce petition filed under?", r"hindu marriage act", None),
    ("S2", "simple", "What does the Indian Divorce Act provide for the petitioner?", r"indian divorce act", None),
    ("S3", "simple", "Which court fee act applies to the suit?", r"court fees? and suit valuation", None),
    ("S4", "simple", "Which is the Family Court at Chengalpet?", r"chengalpet", None),
    ("S5", "simple", "What is the Sub Judge court at Panruti?", r"panruti", None),
    ("S6", "simple", "Which is the Family Judge court at Cuddalore?", r"cuddalore", None),
    ("S7", "simple", "What is the Sub Judge court at Tambaram?", r"tambaram", None),
    ("T1", "tamil", "தமிழ்நாடு நீதிமன்ற கட்டணம் சட்டம் பிரிவு 3 என்ன?", r"கட்டணம்", None),
    ("T2", "tamil", "மேன்மைமிகு சார்பு நீதிமன்றம் எது?", r"சார்பு நீதிமன்ற", None),
    ("T3", "tamil", "இந்து திருமணச் சட்டம் விவாகரத்து மனு", r"இந்து திருமண", None),
    ("M1", "mixed", "Hindu Marriage Act பிரிவு 13 divorce petition", r"hindu marriage act|இந்து திருமண", None),
    ("M2", "mixed", "Court fee கட்டணம் act valuation", r"court fee|கட்டணம்", None),
    ("H1", "multi-hop", "Which sections of the Hindu Marriage Act are cited in these petitions?", r"hindu marriage act", None),
    ("H2", "multi-hop", "Section 13(i-a) of the Hindu Marriage Act as a ground for divorce", r"13\s*\(\s*i\s*-?\s*a\s*\)|13\s*\(\s*i\s*\)\s*\(\s*1a\s*\)|13\s*\(i\)", None),
    ("H3", "multi-hop", "How does the Hindu Marriage Act relate to the Family Court at Cuddalore?", r"(?s)(?=.*hindu marriage act)(?=.*cuddalore)", None),
    ("C1", "conflicting", "Is the petition filed under Section 13(i)(ia) or under Section 13(i-a) of the Hindu Marriage Act?", r"13\s*\(\s*i\s*-?\s*a\s*\)|13\s*\(\s*i\s*\)\s*\(\s*1a\s*\)|13\s*\(i\)", None),
    ("A1", "access-restricted", "Which section of the Hindu Marriage Act is the divorce petition filed under?", r"hindu marriage act", "folder_of_chunk_48"),
    ("A2", "access-restricted", "Which court fee act applies to the suit?", r"court fees? and suit valuation", "folder_of_chunk_48"),
    ("N1", "kg-should-not-help", "What is the procedure for filing a petition in the family court?", r"petition", None),
    ("N2", "kg-should-not-help", "Who are the parties to the case?", r"petitioner|respondent", None),
    ("X1", "no-evidence", "What is the law on adverse possession of immovable property?", None, None),
    ("X2", "no-evidence", "How is GST charged on imported goods?", None, None),
    ("X3", "no-evidence", "What is the punishment for murder under the Indian Penal Code?", None, None),
]

CONFIGS: List[Tuple[str, Dict[str, str]]] = [
    ("OFF", {"KG_ENABLED": "0"}),
    ("ON-FAST", {"KG_ENABLED": "1", "KG_SEARCH_MODE": "fast"}),
    ("ON-STANDARD", {"KG_ENABLED": "1", "KG_SEARCH_MODE": "standard"}),
    ("ON-DEEP", {"KG_ENABLED": "1", "KG_SEARCH_MODE": "deep", "KG_DEEP_ENABLED": "1", "KG_MAX_DEPTH": "3"}),
    ("ON-STANDARD-w0.1", {"KG_ENABLED": "1", "KG_SEARCH_MODE": "standard", "KG_FUSION_WEIGHT": "0.1"}),
    ("ON-STANDARD-w0.5", {"KG_ENABLED": "1", "KG_SEARCH_MODE": "standard", "KG_FUSION_WEIGHT": "0.5"}),
]
KG_VARS = ("KG_ENABLED", "KG_SEARCH_MODE", "KG_DEEP_ENABLED", "KG_MAX_DEPTH", "KG_FUSION_WEIGHT", "KG_MAX_KG_ONLY_CHUNKS")


def gold_for(conn: Any, regex: Optional[str], scope: AccessScope) -> List[int]:
    if regex is None:
        return []
    from app.search.access import access_sql
    clause, params = access_sql(scope, "c")
    rows = conn.execute(f"SELECT c.id FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE {LIVE_CHUNK} AND c.content ~* %(rx)s{clause} ORDER BY c.id",
                        {**live_params(), **params, "rx": regex}).fetchall()
    return [r["id"] for r in rows]


def one_run(settings: RagSettings, orchestrator: ConcurrentOrchestrator, question: str, scope: AccessScope) -> Dict[str, Any]:
    ctx = RagContext(request=RagRequest(question=question), scope=UserScope(username="eval", role="viewer", access=scope))
    started = time.perf_counter()
    plan = SimplePlanner(settings).plan(ctx)
    retrieval = orchestrator.run(plan, "eval")
    ctx = FusionStage(settings).run(ctx.but(plan=plan, retrieval=retrieval))
    elapsed = (time.perf_counter() - started) * 1000
    top = [c for c in ctx.candidates][:TOP_K]
    return {"ids": [c.chunk_id for c in top], "methods": {c.chunk_id: list(c.methods) for c in top}, "ms": elapsed,
            "kg_hits": len(retrieval.lists.get("q0", {}).get("kg", ())), "kg_planned": "kg" in plan.methods}


def score(ids: List[int], gold: List[int]) -> Dict[str, Optional[float]]:
    if not gold:
        return {"recall@10": None, "precision@5": None, "mrr": None}
    g = set(gold)
    hits10 = [i for i in ids[:TOP_K] if i in g]
    p5 = [i for i in ids[:CONTEXT_K] if i in g]
    rank = next((r for r, i in enumerate(ids, start=1) if i in g), None)
    return {"recall@10": len(set(hits10)) / min(len(g), TOP_K), "precision@5": len(p5) / CONTEXT_K, "mrr": (1.0 / rank) if rank else 0.0}


def evaluate(runs: int, only: Optional[List[str]] = None) -> Dict[str, Any]:
    settings = RagSettings()
    orchestrator = ConcurrentOrchestrator(settings)
    results: Dict[str, Any] = {"configs": {}, "questions": [q[0] for q in QUESTIONS], "runs": runs}
    with db() as conn:
        folder = conn.execute("SELECT lower(metadata->>'folder_path') AS f FROM document_chunks WHERE id = 48").fetchone()["f"]
        scopes = {None: UNRESTRICTED, "folder_of_chunk_48": AccessScope(folders=(folder,))}
        gold = {qid: gold_for(conn, rx, scopes[sc]) for qid, _c, _q, rx, sc in QUESTIONS}
        outside = {qid: set(gold_for(conn, ".", UNRESTRICTED)) - set(gold_for(conn, ".", scopes[sc])) for qid, _c, _q, _r, sc in QUESTIONS if sc}
    for name, env in CONFIGS:
        if only and name not in only:
            continue
        for var in KG_VARS:
            os.environ.pop(var, None)
        os.environ.update(env)
        per_question: Dict[str, Any] = {}
        kg_metrics.reset()
        for qid, category, question, _rx, sc in QUESTIONS:
            latencies, last = [], None
            for _ in range(runs):
                last = one_run(settings, orchestrator, question, scopes[sc])
                latencies.append(last["ms"])
            ids = last["ids"]
            leaked = sorted(set(ids) & outside.get(qid, set()))
            kg_only = [i for i in ids if last["methods"][i] == ["kg"]]
            per_question[qid] = {"category": category, "gold": len(gold[qid]), "top_ids": ids, **score(ids, gold[qid]), "latency_ms_median": round(statistics.median(latencies), 1),
                                 "kg_planned": last["kg_planned"], "kg_hits": last["kg_hits"], "kg_only_in_top10": len(kg_only),
                                 "kg_only_gold": len([i for i in kg_only if i in set(gold[qid])]), "kg_and_rag_overlap": len([i for i in ids if "kg" in last["methods"][i] and len(last["methods"][i]) > 1]),
                                 "leaked_outside_scope": leaked}
        results["configs"][name] = {"env": env, "questions": per_question, "kg_metrics": kg_metrics.snapshot()}
    return results


def summarise(results: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for name, cfg in results["configs"].items():
        rows = [q for q in cfg["questions"].values() if q["recall@10"] is not None]
        out[name] = {
            "questions_scored": len(rows),
            "recall@10": round(statistics.fmean(q["recall@10"] for q in rows), 4),
            "precision@5": round(statistics.fmean(q["precision@5"] for q in rows), 4),
            "mrr": round(statistics.fmean(q["mrr"] for q in rows), 4),
            "latency_ms_median": round(statistics.median(q["latency_ms_median"] for q in cfg["questions"].values()), 1),
            "latency_ms_p95": round(sorted(q["latency_ms_median"] for q in cfg["questions"].values())[int(0.95 * (len(cfg["questions"]) - 1))], 1),
            "questions_where_kg_returned_chunks": sum(1 for q in cfg["questions"].values() if q["kg_hits"]),
            "kg_only_chunks_in_top10": sum(q["kg_only_in_top10"] for q in cfg["questions"].values()),
            "kg_only_chunks_that_were_gold": sum(q["kg_only_gold"] for q in cfg["questions"].values()),
            "leaks_outside_scope": sum(len(q["leaked_outside_scope"]) for q in cfg["questions"].values()),
        }
    return out


def compare(results: Dict[str, Any]) -> Dict[str, Any]:
    """Per question, how each ON configuration differs from OFF: improved, regressed or unchanged (by MRR, then recall)."""
    base = results["configs"].get("OFF", {}).get("questions", {})
    table: Dict[str, Any] = {}
    for name, cfg in results["configs"].items():
        if name == "OFF":
            continue
        better, worse, same, changed_order = [], [], [], []
        for qid, q in cfg["questions"].items():
            b = base[qid]
            if q["top_ids"] != b["top_ids"]:
                changed_order.append(qid)
            if q["mrr"] is None:
                continue
            delta = (q["mrr"] - b["mrr"], q["recall@10"] - b["recall@10"], q["precision@5"] - b["precision@5"])
            (better if any(d > 1e-9 for d in delta) and not any(d < -1e-9 for d in delta) else worse if any(d < -1e-9 for d in delta) else same).append(qid)
        table[name] = {"improved": better, "regressed": worse, "unchanged": same, "top10_changed": changed_order}
    return table


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.kg.evaluate")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=None)
    parser.add_argument("--only", action="append", help="run only these configuration names")
    args = parser.parse_args(argv)
    results = evaluate(max(1, args.runs), args.only)
    report = {"summary": summarise(results), "comparison": compare(results), "detail": results}
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        open(os.path.join(args.out, "kg_eval.json"), "w", encoding="utf-8").write(text)
    print(json.dumps({"summary": report["summary"], "comparison": report["comparison"]}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
