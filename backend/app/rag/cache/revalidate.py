"""The checks a cached answer must pass, against the database as it is NOW, before it may be returned (A6).

A cached answer is returned only if a fresh computation would be allowed to return it:
  - it is a verified answer (answered or conflicting, with text, citations and no refusal) under the same API contract;
  - every cited chunk is still live, of an ACTIVE version, of the same version, allowed by the user's AccessScope and by the caller's filters
    (one SQL query with the same fragments every search uses);
  - each citation still points at the same document, version, pages and section;
  - every quote is still found, exactly (A3 rules), in the chunk's current text;
  - no source link is set (Phase D) and the confidence is within RAG_MAX_CONFIDENCE.
Any failure is a reason code; the caller then deletes the entry and computes the answer fresh.
"""
from typing import Dict, Optional

from app.rag.cache.live_state import LiveChunk
from app.rag.prompting.text_tools import neutralize
from app.rag.response_models import RagAnswer
from app.rag.verification.text import quote_is_in

LEVELS = {"insufficient": 0, "low": 1, "medium": 2, "high": 3}
CACHEABLE_STATUSES = ("answered", "conflicting")


def answer_is_verified(answer: RagAnswer) -> bool:
    return (answer.status in CACHEABLE_STATUSES and answer.answer is not None and answer.refusal is None and bool(answer.citations)
            and all(c.quotes for c in answer.citations))


def revalidate_answer(answer: RagAnswer, live: Dict[int, LiveChunk], min_quote_chars: int, max_confidence: str) -> Optional[str]:
    """None when the answer may be returned, else the reason code."""
    if not answer_is_verified(answer):
        return "status"
    for citation in answer.citations:
        chunk = live.get(citation.chunk_id)
        if chunk is None:
            return "not_live_or_not_authorized"
        same = (chunk.document_id == citation.document_id and chunk.version_number == citation.version and chunk.page_start == citation.page_start
                and chunk.page_end == citation.page_end and chunk.section_title == citation.section)
        if not same:
            return "chunk_changed"
        text = neutralize(chunk.content)
        if not all(quote_is_in(quote, text, min_quote_chars) for quote in citation.quotes):
            return "quote"
        if citation.source_url is not None:
            return "source_link"
    if LEVELS.get(answer.confidence or "insufficient", 99) > LEVELS[max_confidence]:
        return "confidence"
    return None
