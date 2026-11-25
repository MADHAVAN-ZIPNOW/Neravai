"""Reading chunks from PostgreSQL for ingestion: read-only, live chunks only, access-filtered, and a small deterministic sample.

- Only chunks of an ACTIVE document version with the live embedding tag are read (the same conditions every search uses).
- The ingestion context's AccessScope is applied in SQL (`access_sql`) and again in Python; chunks outside it are counted as access-denied
  and never read further.
- A chunk without a usable folder_path or case number is NOT ingested: it is counted and skipped (KgAccess refuses it). Nothing is invented.
- The sample is a stratified, deterministic pick (English, Tamil, mixed) spread across documents, preferring chunks that mention a legal
  provision, so a first run is small and representative. A hard cap keeps Phase B away from whole-corpus ingestion."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.kg.access import KgAccess, KgAccessError
from app.search.access import UNRESTRICTED, AccessScope, access_sql
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK, live_params

MAX_SAMPLE = 25                 # Phase B hard cap: there is no full-corpus mode yet
CANDIDATE_LIMIT = 5000
MIN_TOKENS = 40
MIN_CHARS = 200
CUE_REGEX = r"(section|sec\.|\mact\M|article|\mrule\M|order [ivx0-9]+|பிரிவு|சட்டம்|விதி)"
STRATA = ("english", "tamil", "mixed")


class SampleError(ValueError):
    """The request for a sample is not allowed (for example above the cap)."""


@dataclass(frozen=True)
class Candidate:
    chunk_id: int
    document_id: int
    stratum: str
    has_cue: bool


@dataclass(frozen=True)
class ChunkRow:
    chunk_id: int
    document_id: int
    version_id: int
    content: str
    content_hash: str
    metadata: Dict[str, Any]
    access: KgAccess


@dataclass
class ReadStats:
    live_total: int = 0
    visible: int = 0
    access_denied: int = 0
    eligible: int = 0
    skipped: Counter = field(default_factory=Counter)     # reason code -> count


def _stratum(metadata_language: Optional[str]) -> str:
    return metadata_language if metadata_language in ("english", "tamil") else "mixed"


def read_candidates(conn: Any, scope: AccessScope) -> Tuple[List[Candidate], ReadStats]:
    """Classify every live chunk visible to `scope`. No chunk text is read here."""
    stats = ReadStats()
    base = f"FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE {LIVE_CHUNK}"
    stats.live_total = conn.execute(f"SELECT count(*) AS n {base}", live_params()).fetchone()["n"]
    access_clause, access_params = access_sql(scope, "c")
    rows = conn.execute(
        f"SELECT c.id AS chunk_id, c.document_id, c.metadata, c.token_count, length(c.content) AS chars, "
        f"c.metadata->>'language' AS language, (c.content ~* %(cue)s) AS has_cue {base}{access_clause} "
        f"ORDER BY c.id LIMIT %(limit)s", {**live_params(), **access_params, "cue": CUE_REGEX, "limit": CANDIDATE_LIMIT}).fetchall()
    stats.visible = len(rows)
    stats.access_denied = stats.live_total - stats.visible
    candidates: List[Candidate] = []
    for row in rows:
        try:
            access = KgAccess.from_chunk(row["document_id"], row["metadata"])
        except KgAccessError as error:
            stats.skipped[error.code] += 1
            continue
        if not access.allows(scope):                      # last check, in Python, with the same AccessScope rules
            stats.skipped["ACCESS_DENIED_PYTHON_CHECK"] += 1
            continue
        if (row["token_count"] or 0) < MIN_TOKENS or (row["chars"] or 0) < MIN_CHARS:
            stats.skipped["CHUNK_TOO_SHORT"] += 1
            continue
        candidates.append(Candidate(row["chunk_id"], row["document_id"], _stratum(row["language"]), bool(row["has_cue"])))
    stats.eligible = len(candidates)
    return candidates, stats


def pick_sample(candidates: Sequence[Candidate], size: int) -> List[Candidate]:
    """A deterministic, stratified pick: equal shares of English, Tamil and mixed where they exist (the shortfall of a thin stratum goes to the
    others), within a stratum chunks that cite a provision first, one document at a time so no document dominates."""
    if size < 1 or size > MAX_SAMPLE:
        raise SampleError(f"sample size must be between 1 and {MAX_SAMPLE} (there is no full-corpus mode in this phase)")
    queues: Dict[str, List[Candidate]] = {}
    for stratum in STRATA:
        pool = sorted((c for c in candidates if c.stratum == stratum), key=lambda c: (not c.has_cue, c.chunk_id))
        by_document: Dict[int, List[Candidate]] = defaultdict(list)
        for candidate in pool:
            by_document[candidate.document_id].append(candidate)
        order: List[Candidate] = []
        while any(by_document.values()):
            for document_id in sorted(by_document):
                if by_document[document_id]:
                    order.append(by_document[document_id].pop(0))
        queues[stratum] = order
    chosen: List[Candidate] = []
    share, extra = divmod(size, len(STRATA))
    quotas = {stratum: share + (1 if index < extra else 0) for index, stratum in enumerate(STRATA)}
    for stratum in STRATA:
        take = queues[stratum][: quotas[stratum]]
        chosen += take
        queues[stratum] = queues[stratum][len(take):]
    while len(chosen) < size and any(queues.values()):
        for stratum in STRATA:
            if queues[stratum] and len(chosen) < size:
                chosen.append(queues[stratum].pop(0))
    return sorted(chosen, key=lambda c: c.chunk_id)


def fetch_chunks(conn: Any, chunk_ids: Sequence[int], scope: AccessScope = UNRESTRICTED) -> List[ChunkRow]:
    """The text and metadata of chunks that are STILL live and inside `scope` (re-checked at read time). Anything else is simply not returned."""
    if not chunk_ids:
        return []
    access_clause, access_params = access_sql(scope, "c")
    rows = conn.execute(
        f"SELECT c.id AS chunk_id, c.document_id, c.document_version_id, c.content, c.content_hash, c.metadata "
        f"FROM document_chunks c {ACTIVE_VERSION_JOIN} WHERE {LIVE_CHUNK} AND c.id = ANY(%(ids)s){access_clause} ORDER BY c.id",
        {**live_params(), **access_params, "ids": list(chunk_ids)}).fetchall()
    result = []
    for row in rows:
        access = KgAccess.from_chunk(row["document_id"], row["metadata"])      # raises KgAccessError: unreadable metadata is never ingested
        if not access.allows(scope):
            continue
        result.append(ChunkRow(row["chunk_id"], row["document_id"], row["document_version_id"], row["content"], row["content_hash"].strip(),
                               row["metadata"], access))
    return result
