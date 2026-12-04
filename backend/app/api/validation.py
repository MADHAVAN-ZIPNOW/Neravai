from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.db.connection import db

router = APIRouter(prefix="/api/documents", dependencies=[Depends(current_user)])
LIVE = "embedding_model_version NOT LIKE '%%~staging%%'"


def file_validation(job: dict, events: list) -> dict:
    validated = any(e["stage"] == "VALIDATING" and e["status"] == "DONE" for e in events)
    path = (job["source_path"] or "").replace("\\", "/")
    if validated:
        return {"status": "valid", "file_type": (job["meta"] or {}).get("file_type"), "detail": None}
    status = "quarantine" if "/quarantine/" in path else "failed"
    return {"status": status, "file_type": (job["meta"] or {}).get("file_type"), "detail": job["error_message"]}


def duplicate_check(conn, version: dict, events: list) -> dict:
    twin = None
    if version["alternate_of_version_id"]:
        twin = conn.execute(
            "SELECT d.id AS document_id, d.file_name FROM document_versions v JOIN documents d ON d.id = v.document_id "
            "WHERE v.id = %s", (version["alternate_of_version_id"],)).fetchone()
    if twin:
        return {"status": "duplicate-of", "duplicate_of": twin, "detail": "same text already indexed (alternate format)"}
    passed = any(e["stage"] == "DUPLICATE_CHECK" and e["status"] == "DONE" for e in events)
    return {"status": "passed" if passed else "pending", "duplicate_of": None, "detail": None}


def page_mapping(pages: list, expected: int) -> dict:
    numbers = {p["page_number"] for p in pages}
    missing = [n for n in range(1, expected + 1) if n not in numbers]
    return {"expected": expected, "processed": len(pages), "missing": missing,
            "status": "ok" if not missing and len(pages) == expected else "mismatch"}


def ocr_summary(pages: list) -> dict:
    scanned = [p for p in pages if p["extraction_method"] == "ocr"]
    counts = {}
    for page in scanned:
        counts[page["ocr_status"] or "PENDING"] = counts.get(page["ocr_status"] or "PENDING", 0) + 1
    confidences = [p["ocr_confidence"] for p in scanned if p["ocr_confidence"] is not None]
    flagged = counts.get("REVIEW", 0) + counts.get("NEEDS_REVIEW", 0) + counts.get("OCR_FAILED", 0)
    return {"native_pages": len(pages) - len(scanned), "ocr_pages": len(scanned), "method": "ocr" if scanned else "native_text",
            "avg_confidence": round(sum(confidences) / len(confidences), 3) if confidences else None,
            "status_counts": counts, "status": "needs_review" if flagged else "ok"}


def tamil_sanity(pages: list) -> dict:
    """Unreadable pages need review; pages fixed by font conversion are listed too but do not fail the check."""
    listed = [{"page_number": p["page_number"], "reason": p["review_reason"]}
              for p in pages if (p["review_reason"] or "").startswith(("SCRIPT_SANITY", "TEXT_QUALITY", "CONVERTED"))]
    unreadable = [item for item in listed if not item["reason"].startswith("CONVERTED")]
    return {"status": "needs_review" if unreadable else "passed", "pages": listed}


def chunk_validation(conn, version_id: int, limit: int) -> dict:
    row = conn.execute(
        f"SELECT count(*) AS chunks, coalesce(min(token_count), 0) AS min_tokens, coalesce(max(token_count), 0) AS max_tokens, "
        f"coalesce(avg(token_count), 0)::int AS avg_tokens, count(*) - count(DISTINCT content_hash) AS duplicates, "
        f"count(*) FILTER (WHERE token_count > %s) AS over_limit, count(*) FILTER (WHERE token_count < 100) AS short, "
        f"count(embedding) AS embedded FROM document_chunks WHERE document_version_id = %s AND {LIVE}",
        (limit, version_id)).fetchone()
    ok = row["duplicates"] == 0 and row["over_limit"] == 0
    return {**row, "token_limit": limit, "status": "ok" if ok else "problem"}


def acceptance_summary(tests: list, job: dict) -> dict:
    if not tests:
        return {"status": "failed" if job["status"] in ("FAILED", "DEAD_LETTER") else "pending", "tests": []}
    failed = any(not t["passed"] for t in tests)
    if job["status"] in ("FAILED", "DEAD_LETTER"):
        status = "failed"
    elif failed or job["status"] == "COMPLETED_WITH_WARNINGS":
        status = "warnings"
    else:
        status = "passed"
    return {"status": status, "tests": tests}


def rollback_summary(conn, document_id: int, version: dict, job: dict) -> dict:
    active = conn.execute(
        "SELECT v.id, v.version_number FROM documents d JOIN document_versions v ON v.id = d.active_version_id "
        "WHERE d.id = %s", (document_id,)).fetchone()
    status = job["rollback_status"]
    if status == "ROLLED_BACK":
        text = "new version rolled back" + (f"; version {active['version_number']} remains active" if active else "")
    elif status == "ROLLBACK_FAILED":
        text = "rollback failed: manual check needed"
    elif active and active["id"] == version["id"]:
        text = "new version is active; older versions archived"
    else:
        text = "no rollback needed"
    return {"status": status, "active_version_id": active["id"] if active else None,
            "active_version_number": active["version_number"] if active else None, "summary": text}


@router.get("/{document_id}/validation",
        summary="Get document validation report",
        description="Returns the ingestion validation report for a document's latest version: file check, duplicates, page mapping, OCR, Tamil text sanity, sections, tables, chunks, embeddings, pgvector insert, acceptance tests and rollback. Any signed-in user may call it. Answers 404 if the document has no versions or no ingestion job, and 401 if not signed in.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "Document has no versions or no ingestion job"}})
def document_validation(document_id: int):
    from app.core.config import settings

    with db() as conn:
        version = conn.execute(
            "SELECT * FROM document_versions WHERE document_id = %s ORDER BY id DESC LIMIT 1", (document_id,)).fetchone()
        if not version:
            raise HTTPException(404, "document has no versions")
        job = conn.execute(
            "SELECT * FROM ingestion_jobs WHERE document_version_id = %s ORDER BY id DESC LIMIT 1", (version["id"],)).fetchone()
        if not job:
            raise HTTPException(404, "no job for this document")
        events = conn.execute("SELECT stage, status FROM job_events WHERE job_id = %s", (job["id"],)).fetchall()
        pages = conn.execute(
            "SELECT page_number, extraction_method, ocr_confidence, ocr_status, review_reason, table_status "
            "FROM document_pages WHERE document_version_id = %s ORDER BY page_number", (version["id"],)).fetchall()
        sections = conn.execute(
            "SELECT section_kind AS kind, section_title AS title, count(*) AS blocks FROM document_blocks "
            "WHERE document_version_id = %s AND block_type <> 'marker' GROUP BY section_kind, section_title "
            "ORDER BY min(block_index)", (version["id"],)).fetchall()
        tables = conn.execute(
            "SELECT count(*) FILTER (WHERE block_type IN ('table', 'table_review')) AS tables FROM document_blocks "
            "WHERE document_version_id = %s", (version["id"],)).fetchone()["tables"]
        chunks = chunk_validation(conn, version["id"], settings.chunk_max_tokens)
        tests = conn.execute(
            "SELECT test_name AS name, passed, details FROM ingestion_test_results WHERE job_id = %s ORDER BY id",
            (job["id"],)).fetchall()
        index = conn.execute(
            "SELECT indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relname = 'ix_chunks_embedding_hnsw'"
        ).fetchone()
        result = {
            "version_id": version["id"], "job_id": job["id"], "job_status": job["status"],
            "file_validation": file_validation(job, events),
            "duplicate_check": duplicate_check(conn, version, events),
            "page_mapping": page_mapping(pages, version["page_count"] or len(pages)),
            "ocr": ocr_summary(pages),
            "tamil_sanity": tamil_sanity(pages),
            "section_detection": {"headings": (job["meta"] or {}).get("structure", {}).get("headings", 0),
                                  "annexures": (job["meta"] or {}).get("structure", {}).get("annexures", 0),
                                  "sections": sections},
            "table_validation": {"tables": tables, "status": "none" if not tables else (
                "needs_review" if any(p["table_status"] == "TABLE_NEEDS_REVIEW" for p in pages) else "ok"),
                "needs_review_pages": [p["page_number"] for p in pages if p["table_status"] == "TABLE_NEEDS_REVIEW"]},
            "chunk_validation": chunks,
            "embedding_validation": {"expected": chunks["chunks"], "stored": chunks["embedded"],
                                     "status": "ok" if chunks["chunks"] == chunks["embedded"] else "mismatch"},
            "pgvector_insert": {
                "inserted": chunks["embedded"], "index_valid": bool(index and index["indisvalid"]),
                "status": "success" if chunks["embedded"] and version["version_status"] == "ACTIVE" else (
                    "failed" if job["status"] in ("FAILED", "DEAD_LETTER") else (
                        "no_chunks" if job["status"].startswith("COMPLETED") else "pending"))},
            "acceptance": acceptance_summary(tests, job),
            "rollback": rollback_summary(conn, document_id, version, job),
        }
    return result
