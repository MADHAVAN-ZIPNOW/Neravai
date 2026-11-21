"""A4 integration: a conflict found by the code-side sufficiency check is never resolved silently.

If sufficiency.py found two documents giving different dates or amounts, the answer must say so and cite both, even when the model quoted
only one of them. The extra citations use the exact conflicting sentences, and each one passes the same checks as any citation: the source
was in the prompt, it is visible to this user and live right now, and the sentence is found in it word for word.
"""
from typing import Dict, List, Mapping, Set

from app.rag.models import EvidenceItem, ModelCitation, RagContext
from app.rag.verification.text import quote_is_in


def code_conflict_citations(ctx: RagContext, items: Mapping[str, EvidenceItem], visible: Set[int]) -> List[ModelCitation]:
    found = ctx.sufficiency
    if found is None or found.decision != "conflicting":
        return []
    by_chunk: Dict[int, EvidenceItem] = {item.chunk_id: item for item in items.values()}
    citations = []
    for chunk_id in found.conflicting_chunk_ids:
        item, quote = by_chunk.get(chunk_id), found.conflict_quotes.get(chunk_id)
        if item is not None and quote and chunk_id in visible and quote_is_in(quote, item.text, 1):
            citations.append(ModelCitation(source_id=item.source_id, quote=quote))
    return citations if len({c.source_id for c in citations}) >= 2 else []
