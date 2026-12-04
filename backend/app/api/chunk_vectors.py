import math
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user
from app.db.connection import db

router = APIRouter(prefix="/api/documents", dependencies=[Depends(current_user)])

VECTOR_SQL = (
    "SELECT c.embedding::text AS vector_text FROM document_chunks c "
    "JOIN document_versions v ON v.id = c.document_version_id "
    "WHERE c.id = %s AND v.document_id = %s AND c.embedding IS NOT NULL"
)
# Cosine similarity to every other live chunk, so the vector can be sanity-checked against real neighbours.
NEIGHBOUR_SQL = (
    "SELECT c.id AS chunk_id, c.chunk_index, d.id AS document_id, d.file_name, "
    "1 - (c.embedding <=> t.embedding) AS similarity, left(c.content, 140) AS preview "
    "FROM document_chunks c JOIN document_versions v ON v.id = c.document_version_id "
    "JOIN documents d ON d.id = v.document_id "
    "CROSS JOIN (SELECT embedding FROM document_chunks WHERE id = %s) t "
    "WHERE c.id <> %s AND c.embedding IS NOT NULL AND c.embedding_model_version NOT LIKE '%%~staging%%' "
    "ORDER BY c.embedding <=> t.embedding LIMIT 3"
)


def parse_vector(text: str) -> List[float]:
    return [float(part) for part in text.strip("[]").split(",")]


@router.get("/{document_id}/chunks/{chunk_id}/vector", summary="Get a chunk embedding vector",
    description=(
        "Returns the stored embedding of one chunk with summary numbers and its three most similar chunks. Any signed-in user; answers 404 if the chunk has no stored vector."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "This chunk has no stored vector."}})
def get_chunk_vector(document_id: int, chunk_id: int):
    """The stored embedding of one chunk, summary numbers, and its three most similar chunks."""
    with db() as conn:
        row = conn.execute(VECTOR_SQL, (chunk_id, document_id)).fetchone()
        if not row:
            raise HTTPException(404, "this chunk has no stored vector")
        neighbours = conn.execute(NEIGHBOUR_SQL, (chunk_id, chunk_id)).fetchall()
    values = parse_vector(row["vector_text"])
    return {
        "chunk_id": chunk_id,
        "dims": len(values),
        "norm": math.sqrt(sum(value * value for value in values)),
        "min": min(values),
        "max": max(values),
        "mean": sum(values) / len(values),
        "values": [round(value, 5) for value in values],
        "neighbours": [{**item, "similarity": float(item["similarity"])} for item in neighbours],
    }
