"""Stage 2A and 2B: group appearances by canonical chunk id, then merge chunks whose text is exactly the same."""
from typing import Dict, List, Sequence, Tuple

from app.search.result_fusion.models import ChunkRecord, FusionGroup, NormalizedResult
from app.search.result_fusion.rrf import rrf_score
from app.search.result_fusion.text import content_fingerprint


def group_by_chunk(results: Sequence[NormalizedResult], chunks: Dict[int, ChunkRecord]) -> List[FusionGroup]:
    """2A: one group per chunk id holding all its appearances (ranks, scores, methods, query ids). Nothing is dropped."""
    appearances: Dict[int, List[NormalizedResult]] = {}
    for result in results:
        appearances.setdefault(result.chunk_id, []).append(result)
    return [FusionGroup(chunk=chunks[chunk_id], appearances=sorted(
        found, key=lambda r: (r.query_id, r.search_method, r.rank, r.raw_score is None, r.raw_score or 0.0)))
        for chunk_id, found in sorted(appearances.items())]


def representative_key(group: FusionGroup, k: int):
    """Who stands for a set of identical chunks: best RRF potential, best rank, newest version, lowest chunk id."""
    chunk = group.chunk
    return (-rrf_score(group, k), group.best_rank, -chunk.version_created_at.timestamp(), -chunk.version_number,
            chunk.chunk_id)


def exact_content_dedupe(groups: List[FusionGroup], k: int, scope: str = "any") -> Tuple[List[FusionGroup], List[dict]]:
    """2B: chunks with the same normalised text (SHA-256) are duplicates; one representative is kept.

    Chunks with no text are never merged. The removed chunks are listed on the representative and in the returned records,
    and their appearances are not added to the representative's score (identical boilerplate must not snowball).
    scope 'same_document' merges only identical text inside one document.
    """
    buckets: Dict[tuple, List[FusionGroup]] = {}
    for group in groups:
        group.normalized_hash = content_fingerprint(group.chunk.content)
        key = (group.normalized_hash, group.chunk.document_id if scope == "same_document" else None)
        buckets.setdefault(key if group.normalized_hash else ("unique", group.chunk_id), []).append(group)
    kept, records = [], []
    for key, members in sorted(buckets.items(), key=lambda item: min(g.chunk_id for g in item[1])):
        representative = min(members, key=lambda g: representative_key(g, k))
        kept.append(representative)
        duplicates = sorted((g for g in members if g is not representative), key=lambda g: g.chunk_id)
        if duplicates:
            representative.exact_duplicates = [g.chunk_id for g in duplicates]
            records.append({
                "reason": "exact_content", "representative_chunk_id": representative.chunk_id,
                "normalized_content_hash": representative.normalized_hash,
                "duplicate_chunk_ids": representative.exact_duplicates,
                "duplicates": [{"chunk_id": g.chunk_id, "document_id": g.chunk.document_id,
                                "document_version_id": g.chunk.document_version_id} for g in duplicates]})
    return sorted(kept, key=lambda g: g.chunk_id), records
