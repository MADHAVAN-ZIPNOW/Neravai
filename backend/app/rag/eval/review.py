"""Lawyer review round-trip in Excel.

export: draft and needs-revision questions go to a workbook (sheet Questions, sheet Evidence, and a short README). The workbook
holds client text (evidence quotes), so it stays on this PC; it is never committed or sent anywhere.
import: the lawyer fills `decision` (approved / rejected / needs_change), `reviewer` and a comment, and may correct the question and
the evidence. Only rows with a valid decision are applied; every other problem is reported by row and nothing half-valid is saved.
Only approved questions become golden data, with the reviewer, status, time and comment stored.
"""
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError

from app.rag.eval import store
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel

QUESTION_COLUMNS = ["question_id", "question", "language", "intent", "expected_answer_summary", "expected_facts", "required_entities",
                    "required_filters", "tags", "difficulty", "acceptable_refusal", "decision", "reviewer", "comment"]
COLUMN_WIDTHS = {"question_id": 12, "question": 60, "language": 10, "intent": 14, "expected_answer_summary": 40, "expected_facts": 40,
                 "required_entities": 24, "required_filters": 24, "tags": 20, "difficulty": 10, "acceptable_refusal": 10,
                 "decision": 14, "reviewer": 16, "comment": 30}
EVIDENCE_COLUMNS = ["question_id", "document_key", "page_start", "page_end", "evidence_quote", "grade"]
DECISIONS = {"approved": "approved", "rejected": "rejected", "needs_change": "needs_revision", "needs change": "needs_revision"}
README = [
    "How to review (one row per question on the Questions sheet, its evidence on the Evidence sheet):",
    "1. Read the question. Correct it, the language, the entities and the filters if they are wrong.",
    "2. On the Evidence sheet check each row: the document, the page range and the quote must really answer the question.",
    "   Delete wrong rows, add missing ones (same question_id). grade 2 = answers the question, 1 = related.",
    "   expected_facts is a JSON list of the facts a correct answer must contain, for example [\"the petition was dismissed\", \"costs of Rs 5000\"].",
    "   It is a PROXY used to check answers later (not the full truth): list only facts you are sure of. Leave [] if unsure.",
    "3. Fill decision: approved, rejected or needs_change. Fill reviewer (your name) and, if useful, a comment.",
    "4. Leave decision empty for questions you have not reviewed yet. Do not change question_id.",
    "This file contains client text. Keep it on this PC.",
]


def export_review(questions: Sequence[GoldenQuestion], path: str) -> int:
    workbook = Workbook()
    readme = workbook.active
    readme.title = "README"
    for line in README:
        readme.append([line])
    sheet, evidence = workbook.create_sheet("Questions"), workbook.create_sheet("Evidence")
    sheet.append(QUESTION_COLUMNS)
    evidence.append(EVIDENCE_COLUMNS)
    for q in questions:
        sheet.append([q.question_id, q.question, q.language, q.intent, q.expected_answer_summary or "",
                      json.dumps(q.expected_facts, ensure_ascii=False),
                      json.dumps(q.required_entities, ensure_ascii=False), json.dumps(q.required_filters, ensure_ascii=False),
                      ", ".join(q.tags), q.difficulty, "TRUE" if q.acceptable_refusal else "FALSE", "", q.reviewer or "", q.review_comment or ""])
        for label in q.labels:
            evidence.append([q.question_id, label.document_key, label.page_start, label.page_end, label.evidence_quote or "", label.grade])
    choice = DataValidation(type="list", formula1='"approved,rejected,needs_change"', allow_blank=True)
    sheet.add_data_validation(choice)
    decision_column = get_column_letter(QUESTION_COLUMNS.index("decision") + 1)
    choice.add(f"{decision_column}2:{decision_column}{max(len(questions) + 1, 2)}")
    for position, name in enumerate(QUESTION_COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(position)].width = COLUMN_WIDTHS[name]
    workbook.save(path)
    return len(questions)


@dataclass
class ReviewImport:
    questions: List[GoldenQuestion] = field(default_factory=list)  # valid, reviewed rows, ready to save
    errors: List[str] = field(default_factory=list)  # "row 5: ..." (no question text)
    skipped: int = 0  # rows with no decision yet

    def counts(self) -> Dict[str, int]:
        result = {"approved": 0, "rejected": 0, "needs_revision": 0}
        for q in self.questions:
            result[q.review_status] += 1
        return result


def cell(value) -> str:
    return "" if value is None else str(value).strip()


def table(sheet, columns: List[str]) -> List[Dict[str, str]]:
    header = [cell(c) for c in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))]
    missing = [c for c in columns if c not in header]
    if missing:
        raise ValueError(f"sheet {sheet.title} is missing column(s): {', '.join(missing)}")
    return [dict(zip(header, [cell(c) for c in row])) for row in sheet.iter_rows(min_row=2, values_only=True) if any(c is not None for c in row)]


def parse_labels(rows: List[Dict[str, str]], errors: List[str]) -> Dict[str, List[RelevanceLabel]]:
    labels: Dict[str, List[RelevanceLabel]] = {}
    for number, row in enumerate(rows, start=2):
        try:
            labels.setdefault(row["question_id"], []).append(RelevanceLabel(
                document_key=row["document_key"], page_start=int(row["page_start"]), page_end=int(row["page_end"] or row["page_start"]),
                evidence_quote=row["evidence_quote"] or None, grade=int(row["grade"] or 2)))
        except (ValueError, ValidationError):
            errors.append(f"Evidence row {number}: document, pages or grade are not valid")
    return labels


def parse_review(path: str, reviewed_at: Optional[datetime] = None) -> ReviewImport:
    reviewed_at = reviewed_at or datetime.now(timezone.utc)
    result = ReviewImport()
    workbook = load_workbook(path, read_only=True, data_only=True)
    questions = table(workbook["Questions"], QUESTION_COLUMNS)
    labels = parse_labels(table(workbook["Evidence"], EVIDENCE_COLUMNS), result.errors)
    for number, row in enumerate(questions, start=2):
        decision = row["decision"].lower()
        if not decision:
            result.skipped += 1
            continue
        status = DECISIONS.get(decision)
        if status is None:
            result.errors.append(f"Questions row {number}: decision must be approved, rejected or needs_change")
            continue
        try:
            result.questions.append(GoldenQuestion(
                question_id=row["question_id"], question=row["question"], language=row["language"].lower(), intent=row["intent"],
                expected_answer_summary=row["expected_answer_summary"] or None,
                expected_facts=json.loads(row["expected_facts"] or "[]"),
                required_entities=json.loads(row["required_entities"] or "[]"), required_filters=json.loads(row["required_filters"] or "{}"),
                tags=[t.strip() for t in row["tags"].split(",") if t.strip()], difficulty=row["difficulty"].lower() or "medium",
                acceptable_refusal=row["acceptable_refusal"].upper() == "TRUE", review_status=status, reviewer=row["reviewer"] or None, reviewed_at=reviewed_at, review_comment=row["comment"] or None,
                labels=labels.get(row["question_id"], [])))
        except (ValidationError, ValueError) as error:
            # only pydantic's own `msg`: str(error) would include the input values, that is the question text
            reason = "; ".join(e["msg"] for e in error.errors()) if isinstance(error, ValidationError) else "a JSON column is not valid JSON"
            result.errors.append(f"Questions row {number}: {reason}")
    return result


def apply_review(conn, parsed: ReviewImport) -> Dict[str, int]:
    """Save the valid reviewed questions (replacing their evidence with what the lawyer left on the Evidence sheet)."""
    for question in parsed.questions:
        row = conn.execute("SELECT origin FROM eval_questions WHERE question_id = %s", (question.question_id,)).fetchone()
        origin = row["origin"] if row else "lawyer"  # a question the lawyer added is theirs; a reviewed draft stays a draft's origin
        store.save_question(conn, question.model_copy(update={"origin": origin}), created_by=question.reviewer or "reviewer")
    return parsed.counts()
