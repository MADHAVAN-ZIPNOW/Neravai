"""Neighbouring and same-section chunks of anchor chunks, from the database, under EVERY search condition.

The neighbour row itself must pass: live embedding tag (no staging copy), ACTIVE version (no pending or superseded one), the caller's
filters and the AccessScope (build_filter_sql adds both, on the neighbour's own metadata). A neighbour is always in the SAME document
version as its anchor. Read-only transaction with a statement timeout. Nothing is logged.
"""
from typing import Any, Dict, List, Optional, Protocol, Sequence

from app.db.chunks_repo import live_tag
from app.rag.retrieval.connections import ConnectionProvider, PostgresConnections, prepare_connection
from app.search.filters import SearchFilters, build_filter_sql

TIMEOUT_MS = 2000


class NeighborSource(Protocol):
    def fetch(self, anchor_ids: Sequence[int], filters: SearchFilters, window: int, section_max: int, neighbors: bool,
              section: bool) -> List[Dict[str, Any]]: ...


class PostgresNeighborSource:
    def __init__(self, connections: Optional[ConnectionProvider] = None) -> None:
        self.connections = connections or PostgresConnections()

    def fetch(self, anchor_ids: Sequence[int], filters: SearchFilters, window: int, section_max: int, neighbors: bool,
              section: bool) -> List[Dict[str, Any]]:
        if not anchor_ids or filters is None or filters.access is None:
            return []  # no access scope, no expansion: never search without one
        filter_sql, params = build_filter_sql(filters, alias="n")
        sql = ("SELECT n.id AS chunk_id, n.document_id, n.document_version_id, n.content, n.metadata, n.start_page, n.end_page, "
               "n.section_title, a.id AS anchor_id, n.chunk_index - a.chunk_index AS offset "
               "FROM document_chunks a JOIN document_chunks n ON n.document_version_id = a.document_version_id AND n.id <> a.id "
               "JOIN document_versions v ON v.id = n.document_version_id AND v.version_status = 'ACTIVE' "
               "WHERE a.id = ANY(%(anchors)s) AND a.embedding_model_version = %(tag)s AND n.embedding_model_version = %(tag)s "
               "AND ((%(neighbors)s AND abs(n.chunk_index - a.chunk_index) <= %(window)s) OR "
               "(%(section)s AND n.section_title IS NOT NULL AND n.section_title = a.section_title "
               "AND abs(n.chunk_index - a.chunk_index) <= %(section_max)s))"
               f"{filter_sql} ORDER BY a.id, abs(n.chunk_index - a.chunk_index), n.chunk_index")
        values = {**params, "anchors": list(anchor_ids), "tag": live_tag(), "window": window, "section_max": section_max,
                  "neighbors": neighbors, "section": section}
        with self.connections.connection() as conn:
            prepare_connection(conn, TIMEOUT_MS)
            return [dict(row) for row in conn.execute(sql, values).fetchall()]
