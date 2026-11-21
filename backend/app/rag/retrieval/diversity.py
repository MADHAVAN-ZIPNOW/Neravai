"""Keeps one kind of source from taking all the evidence, without throwing good evidence away early.

Why: 52 land-record documents make up 58% of the live corpus and 98.8% of their chunks are tables, so a single document type could
fill every result list. The rules below run AFTER fusion (never during retrieval, so every search still returns its full top-k) and
work on the final scores:
  1. type weights   (optional)  a per-document-type score multiplier, neutral unless configured
  2. document cap               at most N chunks per document (default 3; a per-type override is allowed); the best-scored chunk of every document always survives
  3. evidence selection         the final evidence: at most `evidence_max_chunks` in total (default 8) and, optionally, a per-type maximum
                                (for example {"land_record": 3}); the token budget is then applied to this selection in Phase C
Land records are never excluded: a strong land-record match still appears, it just cannot take every slot. All of it is
deterministic: ties are broken by raw score and then by chunk id.
"""
from collections import Counter
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from app.rag.models import Candidate, DroppedCandidate, RagContext
from app.rag.settings import RagSettings


@dataclass(frozen=True)
class Selection:
    kept: Tuple[Candidate, ...]
    dropped: Tuple[DroppedCandidate, ...]


def order_key(candidate: Candidate):
    return (-candidate.adjusted_score, -candidate.score, candidate.chunk_id)


def apply_type_weights(candidates: Sequence[Candidate], settings: RagSettings) -> Tuple[Candidate, ...]:
    """Multiply each score by its document type's weight (1.0 when none is set) and sort best first."""
    weighted = [c.model_copy(update={"adjusted_score": c.adjusted_score * settings.weight_for(c.document_type)}) if settings.document_type_weights
                else c for c in candidates]
    return tuple(sorted(weighted, key=order_key))


def apply_document_cap(candidates: Sequence[Candidate], settings: RagSettings) -> Selection:
    """At most N chunks per document, best scores first. Everything else is returned as dropped with the reason."""
    per_document: Counter = Counter()
    kept: List[Candidate] = []
    dropped: List[DroppedCandidate] = []
    for candidate in sorted(candidates, key=order_key):
        if per_document[candidate.document_id] >= settings.cap_for(candidate.document_type):
            dropped.append(DroppedCandidate(chunk_id=candidate.chunk_id, document_id=candidate.document_id, reason="document_cap"))
            continue
        per_document[candidate.document_id] += 1
        kept.append(candidate)
    return Selection(tuple(kept), tuple(dropped))


def select_evidence(candidates: Sequence[Candidate], settings: RagSettings) -> Selection:
    """The final evidence: the best chunks up to the global limit, honouring any per-type maximum."""
    per_type: Counter = Counter()
    kept: List[Candidate] = []
    dropped: List[DroppedCandidate] = []
    for candidate in sorted(candidates, key=order_key):
        limit = settings.document_type_max_chunks.get(candidate.document_type or "")
        if limit is not None and per_type[candidate.document_type] >= limit:
            dropped.append(DroppedCandidate(chunk_id=candidate.chunk_id, document_id=candidate.document_id, reason="type_cap"))
        elif len(kept) >= settings.evidence_max_chunks:
            dropped.append(DroppedCandidate(chunk_id=candidate.chunk_id, document_id=candidate.document_id, reason="evidence_limit"))
        else:
            per_type[candidate.document_type] += 1
            kept.append(candidate)
    return Selection(tuple(kept), tuple(dropped))


class DocumentDiversityStage:
    """Pipeline stage: type weights, then the per-document cap, on the fused candidates."""
    name = "diversity"
    required = False

    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def enabled(self, settings: RagSettings) -> bool:
        return True  # the cap is always on; set RAG_MAX_CHUNKS_PER_DOCUMENT high to make it irrelevant

    def run(self, ctx: RagContext) -> RagContext:
        weighted = apply_type_weights(ctx.candidates, self.settings)
        selection = apply_document_cap(weighted, self.settings)
        return ctx.but(candidates=selection.kept, dropped=ctx.dropped + selection.dropped)
