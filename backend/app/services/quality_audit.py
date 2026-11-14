"""How readable is what is stored in the vector DB? Counts chunks by text-quality verdict, per document."""
import time
from collections import defaultdict
from typing import Dict, Tuple

from app.db.connection import db
from app.pipeline.text_quality import assess

CACHE_SECONDS = 30
MAX_DOCUMENTS_LISTED = 25
LIVE = "c.embedding_model_version NOT LIKE '%%~staging%%'"
_cache: Dict[str, Tuple[float, dict]] = {}

# New chunks carry their verdict in metadata; older chunks do not, so only those are scored here.
STORED_SQL = (
    "SELECT v.document_id, d.file_name, c.metadata->'text_quality'->>'verdict' AS verdict, count(*) AS n "
    "FROM document_chunks c JOIN document_versions v ON v.id = c.document_version_id "
    f"JOIN documents d ON d.id = v.document_id WHERE {LIVE} AND c.metadata ? 'text_quality' GROUP BY 1, 2, 3"
)
UNSCORED_SQL = (
    "SELECT v.document_id, d.file_name, c.content FROM document_chunks c "
    "JOIN document_versions v ON v.id = c.document_version_id JOIN documents d ON d.id = v.document_id "
    f"WHERE {LIVE} AND NOT (c.metadata ? 'text_quality')"
)


def collect_counts() -> Dict[Tuple[int, str], Dict[str, int]]:
    counts: Dict[Tuple[int, str], Dict[str, int]] = defaultdict(lambda: {"ok": 0, "suspect": 0, "garbled": 0})
    with db() as conn:
        for row in conn.execute(STORED_SQL).fetchall():
            counts[(row["document_id"], row["file_name"])][row["verdict"]] += row["n"]
        for row in conn.execute(UNSCORED_SQL).fetchall():
            counts[(row["document_id"], row["file_name"])][assess(row["content"]).verdict] += 1
    return counts


def compute_audit() -> dict:
    counts = collect_counts()
    totals = {"ok": 0, "suspect": 0, "garbled": 0}
    documents = []
    for (document_id, file_name), verdicts in counts.items():
        for name, number in verdicts.items():
            totals[name] += number
        if verdicts["suspect"] or verdicts["garbled"]:
            documents.append({"document_id": document_id, "file_name": file_name, **verdicts})
    documents.sort(key=lambda item: (item["garbled"], item["suspect"]), reverse=True)
    unreadable_ids = sorted(item["document_id"] for item in documents if item["garbled"])
    return {"chunks": sum(totals.values()), **totals, "unreadable_document_ids": unreadable_ids,
            "documents_with_problems": documents[:MAX_DOCUMENTS_LISTED]}


def audit() -> dict:
    cached = _cache.get("audit")
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    value = compute_audit()
    _cache["audit"] = (time.monotonic(), value)
    return value
