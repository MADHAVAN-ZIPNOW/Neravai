"""What the cache asks the database: the live-version state (part of every key) and, on every read, the current state of the chunks an entry
depends on.

Live-version state: a fingerprint of every live chunk of every ACTIVE version (count, highest id, sum of ids, sum of version ids) and the
live embedding tag. Ingestion swaps chunks by deleting the live rows and re-tagging new ones (new ids), activating a version deletes the old
version's chunks, and staging chunks carry another tag, so any change to what a search could return changes the fingerprint. Ingestion runs
in other processes; the fingerprint is how this process notices. If it cannot be read, the cache is not used for that request.

Chunk check: the cited/cached chunks that are, right now, live, of an ACTIVE version, of the same version as when cached, allowed by the
AccessScope AND matching the caller's filters (the same SQL fragments every search uses). Text comes back only to re-check quotes in memory;
it is never stored or logged.
"""
import hashlib
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Protocol, Tuple

from app.rag.retrieval.connections import ConnectionProvider, PostgresConnections, prepare_connection
from app.search.filters import SearchFilters, build_filter_sql
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK

CHECK_TIMEOUT_MS = 3000
FINGERPRINT_SQL = (f"SELECT count(*) AS chunks, coalesce(max(c.id), 0) AS max_id, coalesce(sum(c.id), 0) AS id_sum, "
                   f"coalesce(sum(c.document_version_id), 0) AS version_sum FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE {LIVE_CHUNK}")


@dataclass(frozen=True)
class LiveChunk:
    chunk_id: int
    document_id: int
    document_version_id: int
    version_number: Optional[int]
    page_start: int
    page_end: int
    section_title: Optional[str]
    content: str  # held in memory only for the quote re-check


class LiveState(Protocol):
    def fingerprint(self) -> str:
        """A hash of the live-version state. Raises when it cannot be read (the caller then does not use the cache)."""
        ...


class ChunkChecker(Protocol):
    def live_chunks(self, chunks: Iterable[Tuple[int, int]], filters: SearchFilters) -> Dict[int, LiveChunk]:
        """Of the (chunk_id, document_version_id) pairs, the chunks that are live, ACTIVE, of that version and allowed by `filters`
        (caller filters with the AccessScope inside). Raises on a database problem."""
        ...


def _tag() -> str:
    from app.db.chunks_repo import live_tag  # late import: needs the application settings
    return live_tag()


class PostgresLiveState:
    def __init__(self, connections: Optional[ConnectionProvider] = None) -> None:
        self.connections = connections or PostgresConnections()

    def fingerprint(self) -> str:
        tag = _tag()
        with self.connections.connection() as conn:
            prepare_connection(conn, CHECK_TIMEOUT_MS)
            row = conn.execute(FINGERPRINT_SQL, {"tag": tag}).fetchone()
        raw = f"{tag}|{row['chunks']}|{row['max_id']}|{row['id_sum']}|{row['version_sum']}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class PostgresChunkChecker:
    def __init__(self, connections: Optional[ConnectionProvider] = None) -> None:
        self.connections = connections or PostgresConnections()

    def live_chunks(self, chunks: Iterable[Tuple[int, int]], filters: SearchFilters) -> Dict[int, LiveChunk]:
        wanted = dict(chunks)
        if not wanted:
            return {}
        fragment, params = build_filter_sql(filters, "c")  # the caller's filters AND the AccessScope, exactly as every search applies them
        sql = (f"SELECT c.id, c.document_id, c.document_version_id, v.version_number, c.start_page, c.end_page, c.section_title, c.content "
               f"FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE c.id = ANY(%(ids)s) AND {LIVE_CHUNK}{fragment}")
        with self.connections.connection() as conn:
            prepare_connection(conn, CHECK_TIMEOUT_MS)
            rows = conn.execute(sql, {**params, "tag": _tag(), "ids": list(wanted)}).fetchall()
        return {row["id"]: LiveChunk(chunk_id=row["id"], document_id=row["document_id"], document_version_id=row["document_version_id"],
                                     version_number=row["version_number"], page_start=row["start_page"], page_end=row["end_page"],
                                     section_title=row["section_title"], content=row["content"])
                for row in rows if wanted[row["id"]] == row["document_version_id"]}
