"""The database side of fusion: map ids to canonical chunk ids, load live visible chunks, load embeddings.

Only chunks that are live (live tag), of an ACTIVE version, inside the request's metadata filters and inside the user's
access scope are ever loaded, so an unauthorised, staged or superseded chunk cannot take part in deduplication or scoring.
"""
from typing import Dict, Iterable, Optional, Protocol, Sequence

import numpy as np

from app.search.filters import SearchFilters, build_filter_sql
from app.search.result_fusion.models import ChunkRecord
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK, live_params

CHUNK_SQL = (
    "SELECT c.id AS chunk_id, c.document_id, c.document_version_id, c.content, c.content_hash, "
    "c.embedding_model_version, c.start_page, c.end_page, c.section_title, c.metadata, "
    "v.version_number, v.version_status, v.created_at AS version_created_at "
    f"FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE c.id = ANY(%(ids)s) AND {LIVE_CHUNK}"
)
VECTOR_ID_SQL = (
    "SELECT id, chunk_id FROM document_chunk_vectors WHERE id = ANY(%(ids)s) AND vector_kind IN ('chunk', 'table')"
)  # section and page vectors stand for several chunks, so they cannot be mapped to one
EMBEDDING_SQL = "SELECT id, embedding::real[] AS vector FROM document_chunks WHERE id = ANY(%(ids)s) AND embedding IS NOT NULL"


class FusionRepository(Protocol):
    def resolve_vector_ids(self, vector_ids: Sequence[int]) -> Dict[int, int]: ...

    def load_chunks(self, chunk_ids: Iterable[int], filters: Optional[SearchFilters]) -> Dict[int, ChunkRecord]: ...

    def load_embeddings(self, chunk_ids: Sequence[int]) -> Dict[int, np.ndarray]: ...


class PostgresFusionRepository:
    def __init__(self, conn) -> None:
        self.conn = conn

    def resolve_vector_ids(self, vector_ids: Sequence[int]) -> Dict[int, int]:
        if not vector_ids:
            return {}
        rows = self.conn.execute(VECTOR_ID_SQL, {"ids": sorted(set(vector_ids))}).fetchall()
        return {row["id"]: row["chunk_id"] for row in rows}

    def load_chunks(self, chunk_ids: Iterable[int], filters: Optional[SearchFilters]) -> Dict[int, ChunkRecord]:
        ids = sorted(set(chunk_ids))
        if not ids:
            return {}
        filter_sql, filter_params = build_filter_sql(filters)
        rows = self.conn.execute(CHUNK_SQL + filter_sql, {"ids": ids, **live_params(), **filter_params}).fetchall()
        return {row["chunk_id"]: ChunkRecord(
            chunk_id=row["chunk_id"], document_id=row["document_id"], document_version_id=row["document_version_id"],
            content=row["content"] or "", content_hash=(row["content_hash"] or "").strip() or None,
            embedding_model_version=row["embedding_model_version"], page_start=row["start_page"], page_end=row["end_page"],
            section_title=row["section_title"], metadata=row["metadata"] or {}, version_number=row["version_number"],
            version_status=row["version_status"], version_created_at=row["version_created_at"]) for row in rows}

    def load_embeddings(self, chunk_ids: Sequence[int]) -> Dict[int, np.ndarray]:
        if not chunk_ids:
            return {}
        rows = self.conn.execute(EMBEDDING_SQL, {"ids": sorted(set(chunk_ids))}).fetchall()
        return {row["id"]: np.asarray(row["vector"], dtype=np.float32) for row in rows}


