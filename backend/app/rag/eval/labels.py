"""Resolve stable labels (document key, pages, quote) to the chunk ids that are live right now.

Reprocessing a document recreates its chunk ids, so a label never stores one as its key. A label resolves to every live chunk of that
document's active version whose pages overlap the label and (when a quote is given) whose text contains the quote. A label that no
longer resolves is reported as stale with a reason; it is left out of the scores and never counted as a miss.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

from app.db.chunks_repo import live_tag
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel
from app.search.result_fusion.text import containment, normalize_text, shingles

QUOTE_CONTAINMENT = 0.8  # a quote may differ a little (OCR, a line break): this share of its word triples must be in the chunk
CHUNKS_SQL = (
    "SELECT c.id AS chunk_id, c.start_page, c.end_page, c.content FROM documents d "
    "JOIN document_versions v ON v.id = d.active_version_id AND v.version_status = 'ACTIVE' "
    "JOIN document_chunks c ON c.document_version_id = v.id AND c.embedding_model_version = %(tag)s "
    "WHERE d.logical_key = %(key)s AND c.start_page <= %(page_end)s AND c.end_page >= %(page_start)s ORDER BY c.chunk_index")


@dataclass
class Resolution:
    relevance: Dict[int, int] = field(default_factory=dict)  # live chunk id -> grade
    required_pages: Set[Tuple[str, int]] = field(default_factory=set)  # (document key, page) the evidence covers
    stale: List[Dict[str, str]] = field(default_factory=list)  # {"label": "3", "reason": "..."} (no text, only the label position)

    @property
    def evaluable(self) -> bool:
        return bool(self.relevance)


def quote_in_text(quote: str, text: str) -> bool:
    wanted, found = normalize_text(quote), normalize_text(text)
    if not wanted:
        return True
    if wanted in found:
        return True
    grams = shingles(quote, 3)
    return len(grams) >= 3 and containment(grams, shingles(text, 3)) >= QUOTE_CONTAINMENT


def resolve_label(conn, label: RelevanceLabel) -> Tuple[Dict[int, int], str]:
    """(chunk id -> grade, '') when the label resolves, or ({}, reason) when it is stale."""
    rows = conn.execute(CHUNKS_SQL, {"tag": live_tag(), "key": label.document_key, "page_start": label.page_start,
                                     "page_end": label.page_end}).fetchall()
    if not rows:
        exists = conn.execute("SELECT 1 FROM documents d JOIN document_versions v ON v.id = d.active_version_id AND "
                              "v.version_status = 'ACTIVE' WHERE d.logical_key = %s", (label.document_key,)).fetchone()
        return {}, "no live chunk on these pages" if exists else "document is not active"
    matching = [r for r in rows if not label.evidence_quote or quote_in_text(label.evidence_quote, r["content"])]
    if not matching:
        return {}, "evidence quote not found on these pages"
    return {r["chunk_id"]: label.grade for r in matching}, ""


def resolve(conn, question: GoldenQuestion) -> Resolution:
    resolution = Resolution()
    for position, label in enumerate(question.labels, start=1):
        resolution.required_pages.update((label.document_key, p) for p in range(label.page_start, label.page_end + 1))
        found, reason = resolve_label(conn, label)
        if reason:
            resolution.stale.append({"label": str(position), "reason": reason})
        for chunk_id, grade in found.items():
            resolution.relevance[chunk_id] = max(grade, resolution.relevance.get(chunk_id, 0))
    return resolution
