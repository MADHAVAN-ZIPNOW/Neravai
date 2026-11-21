"""Golden questions, labels and stored runs in PostgreSQL (psycopg). Functions take the caller's connection and transaction."""
import hashlib
import json
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from psycopg.types.json import Jsonb

from app.rag.eval.golden import GoldenQuestion, RelevanceLabel
from app.search.result_fusion.text import normalize_text

QUESTION_COLUMNS = ("question_id, question, language, intent, expected_answer_summary, expected_facts, required_entities, required_filters, "
                    "acceptable_refusal, difficulty, tags, origin, review_status, reviewer, reviewed_at, review_comment, notes")


def quote_hash(quote: Optional[str]) -> Optional[str]:
    normalised = normalize_text(quote)
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest() if normalised else None


def save_question(conn, question: GoldenQuestion, created_by: str = "system") -> None:
    """Insert or update a question and replace its labels (both in the caller's transaction)."""
    conn.execute(
        "INSERT INTO eval_questions (question_id, question, language, intent, expected_answer_summary, expected_facts, required_entities, "
        "required_filters, acceptable_refusal, difficulty, tags, origin, review_status, reviewer, reviewed_at, review_comment, "
        "notes, created_by) VALUES (%(id)s, %(question)s, %(language)s, %(intent)s, %(summary)s, %(facts)s, %(entities)s, %(filters)s, "
        "%(refusal)s, %(difficulty)s, %(tags)s, %(origin)s, %(status)s, %(reviewer)s, %(reviewed_at)s, %(comment)s, %(notes)s, %(by)s) "
        "ON CONFLICT (question_id) DO UPDATE SET question = EXCLUDED.question, language = EXCLUDED.language, intent = EXCLUDED.intent, "
        "expected_answer_summary = EXCLUDED.expected_answer_summary, expected_facts = EXCLUDED.expected_facts, "
        "required_entities = EXCLUDED.required_entities, "
        "required_filters = EXCLUDED.required_filters, acceptable_refusal = EXCLUDED.acceptable_refusal, difficulty = EXCLUDED.difficulty, "
        "tags = EXCLUDED.tags, review_status = EXCLUDED.review_status, reviewer = EXCLUDED.reviewer, reviewed_at = EXCLUDED.reviewed_at, "
        "review_comment = EXCLUDED.review_comment, notes = EXCLUDED.notes, updated_at = now()",
        {"id": question.question_id, "question": question.question, "language": question.language, "intent": question.intent,
         "summary": question.expected_answer_summary, "facts": Jsonb(question.expected_facts),
         "entities": Jsonb(question.required_entities),
         "filters": Jsonb(question.required_filters), "refusal": question.acceptable_refusal, "difficulty": question.difficulty,
         "tags": question.tags, "origin": question.origin, "status": question.review_status, "reviewer": question.reviewer,
         "reviewed_at": question.reviewed_at, "comment": question.review_comment, "notes": question.notes, "by": created_by})
    conn.execute("DELETE FROM eval_relevance_labels WHERE question_id = %s", (question.question_id,))
    for label in question.labels:
        conn.execute(
            "INSERT INTO eval_relevance_labels (question_id, document_key, page_start, page_end, evidence_quote, quote_hash, grade) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)", (question.question_id, label.document_key, label.page_start, label.page_end,
                                                    label.evidence_quote, quote_hash(label.evidence_quote), label.grade))


def load_questions(conn, statuses: Optional[Sequence[str]] = None, ids: Optional[Sequence[str]] = None) -> List[GoldenQuestion]:
    rows = conn.execute(
        f"SELECT {QUESTION_COLUMNS} FROM eval_questions WHERE (%(statuses)s::text[] IS NULL OR review_status = ANY(%(statuses)s)) "
        "AND (%(ids)s::text[] IS NULL OR question_id = ANY(%(ids)s)) ORDER BY question_id",
        {"statuses": list(statuses) if statuses else None, "ids": list(ids) if ids else None}).fetchall()
    labels: Dict[str, List[RelevanceLabel]] = {}
    for row in conn.execute("SELECT question_id, document_key, page_start, page_end, evidence_quote, grade FROM eval_relevance_labels "
                            "ORDER BY id").fetchall():
        labels.setdefault(row["question_id"], []).append(RelevanceLabel(
            document_key=row["document_key"], page_start=row["page_start"], page_end=row["page_end"],
            evidence_quote=row["evidence_quote"], grade=row["grade"]))
    return [GoldenQuestion(question_id=r["question_id"], question=r["question"], language=r["language"], intent=r["intent"],
                           expected_answer_summary=r["expected_answer_summary"], expected_facts=r["expected_facts"],
                           required_entities=r["required_entities"],
                           required_filters=r["required_filters"], acceptable_refusal=r["acceptable_refusal"],
                           difficulty=r["difficulty"], tags=list(r["tags"] or []), origin=r["origin"],
                           review_status=r["review_status"], reviewer=r["reviewer"], reviewed_at=r["reviewed_at"],
                           review_comment=r["review_comment"], notes=r["notes"], labels=labels.get(r["question_id"], []))
            for r in rows]


def set_review(conn, question_id: str, status: str, reviewer: str, reviewed_at: datetime, comment: Optional[str]) -> None:
    conn.execute("UPDATE eval_questions SET review_status = %s, reviewer = %s, reviewed_at = %s, review_comment = %s, "
                 "updated_at = now() WHERE question_id = %s", (status, reviewer, reviewed_at, comment, question_id))


def save_run(conn, report: dict, rows: Sequence[dict]) -> int:
    """Store a finished run: its report JSON and one row per question and method. Returns the run id."""
    meta = report["run"]
    run_id = conn.execute(
        "INSERT INTO eval_runs (label, git_commit, embedding_tag, dataset_hash, n_questions, config, report, finished_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, now()) RETURNING id",
        (meta.get("label"), meta.get("git_commit"), meta.get("embedding_tag"), meta["dataset_hash"], meta["n_questions"],
         Jsonb(meta.get("config", {})), Jsonb(report))).fetchone()["id"]
    for row in rows:
        conn.execute("INSERT INTO eval_run_results (run_id, question_id, method, ranked_chunk_ids, metrics, latency_ms, error) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s)", (run_id, row["question_id"], row["method"], row["ranked_chunk_ids"],
                                                              Jsonb(row["metrics"]), row["latency_ms"], row["error"]))
    return run_id


def load_run(conn, ref: str = "latest") -> Optional[dict]:
    """A stored report by run id, by label (newest with that label), or 'latest'. None when there is none."""
    if ref == "latest":
        row = conn.execute("SELECT id, report FROM eval_runs ORDER BY id DESC LIMIT 1").fetchone()
    elif str(ref).isdigit():
        row = conn.execute("SELECT id, report FROM eval_runs WHERE id = %s", (int(ref),)).fetchone()
    else:
        row = conn.execute("SELECT id, report FROM eval_runs WHERE label = %s ORDER BY id DESC LIMIT 1", (ref,)).fetchone()
    if not row:
        return None
    report = row["report"]
    report["run"]["id"] = row["id"]
    return report


def previous_run(conn, before_id: int) -> Optional[dict]:
    row = conn.execute("SELECT id FROM eval_runs WHERE id < %s ORDER BY id DESC LIMIT 1", (before_id,)).fetchone()
    return load_run(conn, str(row["id"])) if row else None


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, indent=2)
