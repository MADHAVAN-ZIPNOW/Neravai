"""Overview numbers that never overlap: every received file lands in exactly one box, so the boxes add up."""

FINISHED = "('COMPLETED', 'COMPLETED_WITH_WARNINGS')"
STOPPED = "('FAILED', 'DEAD_LETTER', 'SUPERSEDED', 'ARCHIVED')"
ENDED = "('COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'DEAD_LETTER', 'SUPERSEDED', 'ARCHIVED')"  # finished or stopped
HELD_PAGE = "(p.ocr_status IN ('NEEDS_REVIEW', 'OCR_FAILED') OR p.table_status = 'TABLE_NEEDS_REVIEW')"

# One row per document: its newest version, that version's latest job, how many chunks it has in the vector DB,
# and whether any page is held back for review.
DOCUMENT_BUCKETS_SQL = f"""
WITH latest AS (
  SELECT j.status AS job_status,
    (SELECT count(*) FROM document_chunks c WHERE c.document_version_id = v.id
       AND c.embedding_model_version NOT LIKE '%%~staging%%') AS chunks,
    EXISTS (SELECT 1 FROM document_pages p WHERE p.document_version_id = v.id AND {HELD_PAGE}) AS has_held_pages
  FROM documents d
  JOIN LATERAL (SELECT id FROM document_versions WHERE document_id = d.id ORDER BY id DESC LIMIT 1) v ON true
  LEFT JOIN LATERAL (SELECT status FROM ingestion_jobs WHERE document_version_id = v.id ORDER BY id DESC LIMIT 1) j ON true
)
SELECT
  count(*) FILTER (WHERE job_status IN {FINISHED} AND chunks > 0 AND NOT has_held_pages) AS in_vector_db,
  count(*) FILTER (WHERE job_status IN {FINISHED} AND chunks > 0 AND has_held_pages) AS partly_in_vector_db,
  count(*) FILTER (WHERE job_status IN {FINISHED} AND chunks = 0) AS needs_review,
  count(*) FILTER (WHERE job_status IN {STOPPED}) AS failed_or_skipped,
  count(*) FILTER (WHERE job_status IS NULL OR job_status NOT IN {ENDED}) AS in_progress
FROM latest
"""

# Files the watcher picked up that never became a document: still waiting, rejected at validation, or skipped duplicates.
NO_DOCUMENT_SQL = f"""
SELECT
  count(*) FILTER (WHERE status NOT IN {ENDED}) AS waiting,
  count(*) FILTER (WHERE status IN ('FAILED', 'DEAD_LETTER')) AS rejected,
  count(*) FILTER (WHERE status IN ('COMPLETED', 'COMPLETED_WITH_WARNINGS', 'SUPERSEDED', 'ARCHIVED')) AS skipped
FROM ingestion_jobs WHERE document_version_id IS NULL
"""

DATA_SQL = f"""
SELECT
  (SELECT count(*) FROM document_pages p JOIN (SELECT max(id) AS id FROM document_versions GROUP BY document_id) lv
     ON lv.id = p.document_version_id WHERE {HELD_PAGE}) AS pages_held,
  (SELECT count(*) FROM document_chunks
     WHERE embedding_model_version NOT LIKE '%%~staging%%' AND embedding IS NULL) AS chunks_without_vector
"""


FINISHED_EMPTY_SQL = f"""
SELECT d.id AS document_id FROM documents d
JOIN LATERAL (SELECT id FROM document_versions WHERE document_id = d.id ORDER BY id DESC LIMIT 1) v ON true
JOIN LATERAL (SELECT status FROM ingestion_jobs WHERE document_version_id = v.id ORDER BY id DESC LIMIT 1) j ON true
WHERE j.status IN {FINISHED} AND d.file_type <> 'image'
  AND NOT EXISTS (SELECT 1 FROM document_chunks c WHERE c.document_version_id = v.id
                  AND c.embedding_model_version NOT LIKE '%%~staging%%')
  AND EXISTS (SELECT 1 FROM document_pages p WHERE p.document_version_id = v.id
              AND (p.review_reason LIKE 'SCRIPT_SANITY%%' OR p.review_reason LIKE 'TEXT_QUALITY%%'))
"""

# Documents that have an unfinished job right now: they must not be started a second time.
BUSY_DOCUMENTS_SQL = """
SELECT DISTINCT v.document_id FROM ingestion_jobs j JOIN document_versions v ON v.id = j.document_version_id
WHERE NOT (j.status = ANY(%s))
"""


def finished_empty_document_ids(conn) -> list:
    """Finished documents with nothing searchable because their text was unreadable.

    Photos, ID cards and low-confidence scans are left out: reading them again gives the same result.
    """
    return [row["document_id"] for row in conn.execute(FINISHED_EMPTY_SQL).fetchall()]


def busy_document_ids(conn, finished_statuses: list) -> set:
    """Documents with a job whose status is NOT one of `finished_statuses`, i.e. a job still working."""
    rows = conn.execute(BUSY_DOCUMENTS_SQL, (finished_statuses,)).fetchall()
    return {row["document_id"] for row in rows}


def file_buckets(conn) -> dict:
    documents = conn.execute(DOCUMENT_BUCKETS_SQL).fetchone()
    loose = conn.execute(NO_DOCUMENT_SQL).fetchone()
    data = conn.execute(DATA_SQL).fetchone()
    in_progress = documents["in_progress"] + loose["waiting"]
    failed_or_skipped = documents["failed_or_skipped"] + loose["rejected"] + loose["skipped"]
    received = (documents["in_vector_db"] + documents["partly_in_vector_db"] + documents["needs_review"]
                + in_progress + failed_or_skipped)
    return {
        "files_received": received,
        "in_vector_db": documents["in_vector_db"],
        "partly_in_vector_db": documents["partly_in_vector_db"],
        "needs_review": documents["needs_review"],
        "in_progress": in_progress,
        "failed_or_skipped": failed_or_skipped,
        "pages_held": data["pages_held"],
        "chunks_without_vector": data["chunks_without_vector"],
    }
