"""Citation validation, in code. A citation the model wrote is kept only if
  1. its source id is one of the sources actually given in this request (it exists in the retrieved context),
  2. its chunk is, right now, authorised for this user by the AccessScope, and
  3. its chunk belongs to a live version (ACTIVE version, live embedding tag, not staging).
Invalid citations are removed; a claim left with no valid citation is dropped. The caller refuses when no claim remains.
The check in (2) and (3) runs again in the database at answer time, so a document that was superseded or withdrawn, or an access rule that
changed, between retrieval and answer cannot slip through.
"""
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, List, Mapping, Optional, Protocol, Set, Tuple

from app.db.chunks_repo import live_tag
from app.rag.models import EvidenceItem, ModelCitation, ModelClaim
from app.rag.retrieval.connections import ConnectionProvider, PostgresConnections, prepare_connection
from app.search.access import AccessScope, access_sql
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK

CHECK_TIMEOUT_MS = 3000


class ChunkVisibility(Protocol):
    def visible(self, chunks: Iterable[Tuple[int, int]], scope: Optional[AccessScope]) -> Set[int]:
        """Of the (chunk_id, document_version_id) pairs, the chunk ids that are live and allowed for `scope` right now."""
        ...


class PostgresChunkVisibility:
    def __init__(self, connections: Optional[ConnectionProvider] = None) -> None:
        self.connections = connections or PostgresConnections()

    def visible(self, chunks: Iterable[Tuple[int, int]], scope: Optional[AccessScope]) -> Set[int]:
        wanted = dict(chunks)
        if not wanted:
            return set()
        fragment, params = access_sql(scope, "c")
        sql = (f"SELECT c.id, c.document_version_id FROM document_chunks c {ACTIVE_VERSION_JOIN} "
               f"WHERE c.id = ANY(%(ids)s) AND {LIVE_CHUNK}{fragment}")
        with self.connections.connection() as conn:
            prepare_connection(conn, CHECK_TIMEOUT_MS)
            rows = conn.execute(sql, {**params, "tag": live_tag(), "ids": list(wanted)}).fetchall()
        return {row["id"] for row in rows if wanted[row["id"]] == row["document_version_id"]}


@dataclass(frozen=True)
class CheckedClaim:
    claim: ModelClaim
    citations: Tuple[ModelCitation, ...]  # the citations that survived

    @property
    def source_ids(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(citation.source_id for citation in self.citations))


@dataclass
class CitationReport:
    claims: List[CheckedClaim] = field(default_factory=list)
    citations_removed: int = 0
    claims_dropped: int = 0
    reasons: Counter = field(default_factory=Counter)  # code -> count, for the trace


def check_citations(claims: Iterable[ModelClaim], items: Mapping[str, EvidenceItem], visible_chunk_ids: Set[int]) -> CitationReport:
    report = CitationReport()
    for claim in claims:
        surviving: List[ModelCitation] = []
        for citation in claim.citations:
            item = items.get(citation.source_id)
            if item is None:
                report.citations_removed += 1
                report.reasons["unknown_source"] += 1
            elif item.chunk_id not in visible_chunk_ids:
                report.citations_removed += 1
                report.reasons["not_live_or_not_authorized"] += 1
            else:
                surviving.append(citation)
        if surviving:
            report.claims.append(CheckedClaim(claim, tuple(surviving)))
        else:
            report.claims_dropped += 1
    return report
