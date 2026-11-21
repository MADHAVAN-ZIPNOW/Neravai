"""Neighbour and parent-section expansion (OFF by default: RAG_QUALITY_NEIGHBOR_EXPANSION_ENABLED, RAG_QUALITY_PARENT_SECTION_ENABLED).

Only the best RAG_QUALITY_NEIGHBOR_ANCHORS candidates are expanded, and a neighbour is added only if it holds RAG_QUALITY_NEIGHBOR_MIN_COVERAGE of
the question's content words: expansion completes an answer (the paragraph before or after), it never fills the budget. Each added chunk is its own source
with its own id, document, version, pages and section, placed next to its anchor in document order. The token budget is still enforced by
the context builder, and the A3 citation check re-verifies every cited chunk (live, in scope) at answer time.
"""
from typing import Any, Dict, List, Sequence

from app.rag.models import Candidate
from app.rag.query.terms import content_terms, coverage


def to_candidate(row: Dict[str, Any], anchor: Candidate) -> Candidate:
    metadata = row.get("metadata") or {}
    return Candidate(chunk_id=row["chunk_id"], document_id=row["document_id"], document_version_id=row["document_version_id"],
                     version_number=metadata.get("version_number"), document_type=metadata.get("document_type"), court=metadata.get("court"),
                     page_start=row["start_page"], page_end=row["end_page"], section_title=row.get("section_title"), content=row["content"],
                     metadata=metadata, score=anchor.score, adjusted_score=anchor.adjusted_score, methods=("neighbor",), query_ids=anchor.query_ids)


def expand(candidates: Sequence[Candidate], rows: Sequence[Dict[str, Any]], question: str, anchors: int, min_coverage: float = 0.34) -> List[Candidate]:
    terms = content_terms(question)
    anchor_ids = {c.chunk_id for c in list(candidates)[:anchors]}
    present = {c.chunk_id for c in candidates}
    by_anchor: Dict[int, List[Dict[str, Any]]] = {}
    for row in rows:
        by_anchor.setdefault(row["anchor_id"], []).append(row)
    result: List[Candidate] = []
    for candidate in candidates:
        if candidate.chunk_id not in anchor_ids:
            result.append(candidate)
            continue
        before, after = [], []
        for row in by_anchor.get(candidate.chunk_id, []):
            if row["chunk_id"] in present or not terms or coverage(terms, row["content"]) < min_coverage:
                continue
            present.add(row["chunk_id"])
            (before if row["offset"] < 0 else after).append((row["offset"], to_candidate(row, candidate)))
        result += [c for _, c in sorted(before)] + [candidate] + [c for _, c in sorted(after)]
    return result
