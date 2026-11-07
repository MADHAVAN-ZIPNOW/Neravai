"""A plain rating of what the vector DB holds: is it readable, searchable, complete and checked?

The rating covers STORAGE quality only. It cannot say whether a question will find the right row: there is no
search module yet, so that is listed under "not measured" rather than guessed.
"""
from typing import List, Optional

from app.db.connection import db
from app.db.overview_repo import file_buckets
from app.services import quality_audit

WEIGHTS = {"readable_text": 35, "pages_searchable": 25, "vectors_complete": 20, "checks_passed": 20}
GRADES = ((95.0, "A"), (85.0, "B"), (70.0, "C"), (50.0, "D"))
NOT_MEASURED = [
    "Whether real questions find the right row or paragraph (there is no search module yet; the Search check "
    "below tests questions built from the stored text, which is a fair floor but not the real thing).",
    "Whether decoded Tamil matches the original page word for word (only checked when a file's font is decoded: "
    "then it is compared with an independent OCR reading).",
    "Photos and ID cards waiting in the Images tab (they are held on purpose and are not stored).",
]
CHECKS_SQL = (
    "SELECT count(*) AS total, count(*) FILTER (WHERE t.passed) AS passed FROM ingestion_test_results t "
    "WHERE t.job_id = (SELECT max(j.id) FROM ingestion_jobs j WHERE j.document_version_id = t.document_version_id)"
)
TOTALS_SQL = (
    "SELECT (SELECT count(*) FROM document_pages) AS pages, "
    "(SELECT count(embedding) FROM document_chunks WHERE embedding_model_version NOT LIKE '%%~staging%%') AS vectors"
)


def ratio(part: float, whole: float) -> Optional[float]:
    return part / whole if whole else None


def grade_for(score: float) -> str:
    return next((letter for floor, letter in GRADES if score >= floor), "F")


def cap_for(unreadable_share: float) -> float:
    """Storing unreadable text is the worst failure, so it caps the score however good everything else is."""
    if unreadable_share > 0.10:
        return 49.0
    if unreadable_share > 0.01:
        return 79.0
    return 94.0 if unreadable_share > 0 else 100.0


def rate(criteria: List[dict], unreadable_share: float = 0.0) -> dict:
    """Weighted average (0-100) of the criteria that can be measured, capped by unreadable text, and its grade."""
    measured = [c for c in criteria if c["value"] is not None]
    weight = sum(c["weight"] for c in measured)
    if not weight:
        return {"score": None, "grade": "-"}
    score = min(round(sum(c["value"] * c["weight"] for c in measured) / weight * 100, 1), cap_for(unreadable_share))
    return {"score": score, "grade": grade_for(score)}


def build_criteria(chunks: dict, pages_total: int, pages_held: int, vectors: int, checks: dict) -> List[dict]:
    chunk_count = chunks["ok"] + chunks["suspect"] + chunks["garbled"]
    return [
        {"name": "readable_text", "label": "Stored text is readable",
         "value": ratio(chunks["ok"] + 0.5 * chunks["suspect"], chunk_count),
         "detail": f"{chunks['ok']} readable, {chunks['suspect']} doubtful, {chunks['garbled']} unreadable of {chunk_count} chunks"},
        {"name": "pages_searchable", "label": "Pages that made it into the vector DB",
         "value": ratio(pages_total - pages_held, pages_total),
         "detail": f"{pages_total - pages_held} of {pages_total} pages ({pages_held} held back for review)"},
        {"name": "vectors_complete", "label": "Chunks that have a vector",
         "value": ratio(vectors, chunk_count), "detail": f"{vectors} of {chunk_count} chunks"},
        {"name": "checks_passed", "label": "Automatic checks that passed",
         "value": ratio(checks["passed"], checks["total"]), "detail": f"{checks['passed']} of {checks['total']} checks on the latest runs"},
    ]


def scorecard() -> dict:
    audit = quality_audit.audit()
    with db() as conn:
        held = file_buckets(conn)["pages_held"]
        totals = conn.execute(TOTALS_SQL).fetchone()
        checks = conn.execute(CHECKS_SQL).fetchone()
    criteria = [{**c, "weight": WEIGHTS[c["name"]]} for c in
                build_criteria(audit, totals["pages"], held, totals["vectors"], checks)]
    unreadable_share = ratio(audit["garbled"], audit["chunks"]) or 0.0
    return {**rate(criteria, unreadable_share), "criteria": criteria, "not_measured": NOT_MEASURED,
            "chunks": audit["chunks"], "unreadable_chunks": audit["garbled"],
            "documents_with_problems": audit["documents_with_problems"]}
