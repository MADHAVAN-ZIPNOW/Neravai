"""The chunk fields every search method returns, and the live-chunk conditions they all share."""
from typing import Dict

from app.db.chunks_repo import live_tag

CHUNK_COLUMNS = ("c.id AS chunk_id, c.document_id, c.document_version_id, c.content, c.metadata, "
                 "c.start_page, c.end_page, c.section_title, c.paragraph_numbers")
# Only chunks of the version that passed acceptance are searchable (a new document's chunks carry the live tag while
# its job is still running), and staging chunks of a re-run are never returned.
ACTIVE_VERSION_JOIN = "JOIN document_versions v ON v.id = c.document_version_id AND v.version_status = 'ACTIVE'"
LIVE_CHUNK = "c.embedding_model_version = %(tag)s"


def live_params() -> Dict[str, object]:
    return {"tag": live_tag()}


def to_hit(row: dict, **scores) -> dict:
    """One result: chunk id, document id, content, metadata, page range, plus the method's scores."""
    return {
        "chunk_id": row["chunk_id"],
        "document_id": row["document_id"],
        "document_version_id": row["document_version_id"],
        "content": row["content"],
        "metadata": row["metadata"],
        "start_page": row["start_page"],
        "end_page": row["end_page"],
        "section_title": row["section_title"],
        "paragraph_numbers": list(row["paragraph_numbers"] or []),
        **scores,
    }
