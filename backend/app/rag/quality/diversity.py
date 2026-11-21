"""Evidence diversity: the prompt gets complementary evidence, not several copies of the same passage.

1. Near-duplicates: a candidate whose word 3-grams overlap a better-ranked kept candidate by RAG_QUALITY_NEAR_DUPLICATE_THRESHOLD or more is
   dropped (a scanned copy, a re-filed annexure). The better-ranked one stays, with its own identity.
2. Section / page diversity: at most RAG_QUALITY_MAX_CHUNKS_PER_SECTION chunks from one section of one document version (or from one page when
   the chunk has no section). Relevance order is never changed: an earlier version that moved other sections first lost required evidence
   in the evaluation (docs/reports/retrieval-quality.md), so diversity only removes copies and over-represented sections.
Chunks the sufficiency check found in conflict are never dropped and stay in front: removing one would hide the conflict.
Nothing is merged or rewritten: every kept candidate is an original chunk with its own id, document, version, pages and section.
"""
from collections import Counter
from typing import Iterable, List, Sequence, Set, Tuple

from app.rag.models import Candidate, DroppedCandidate
from app.rag.quality.textsim import similarity
from app.rag.settings import RagSettings


def section_key(candidate: Candidate) -> tuple:
    return (candidate.document_version_id, candidate.section_title or f"page {candidate.page_start}")


def remove_near_duplicates(candidates: Sequence[Candidate], threshold: float, protected: Set[int]) -> Tuple[List[Candidate], List[DroppedCandidate]]:
    kept: List[Candidate] = []
    dropped: List[DroppedCandidate] = []
    for candidate in candidates:
        if candidate.chunk_id not in protected and any(similarity(candidate.content, other.content) >= threshold for other in kept):
            dropped.append(DroppedCandidate(chunk_id=candidate.chunk_id, document_id=candidate.document_id, reason="near_duplicate"))
        else:
            kept.append(candidate)
    return kept, dropped


def cap_sections(candidates: Sequence[Candidate], per_section: int, protected: Set[int]) -> Tuple[List[Candidate], List[DroppedCandidate]]:
    """Relevance order is kept (the A5 evaluation showed that promoting other sections above a relevant chunk loses required evidence);
    a section only gives up its chunks beyond the cap. Protected (conflicting) chunks stay in front and are never capped."""
    kept, dropped = [], []
    seen: Counter = Counter()
    for candidate in candidates:
        key = section_key(candidate)
        if candidate.chunk_id not in protected and seen[key] >= per_section:
            dropped.append(DroppedCandidate(chunk_id=candidate.chunk_id, document_id=candidate.document_id, reason="section_cap"))
            continue
        seen[key] += 1
        kept.append(candidate)
    return [c for c in kept if c.chunk_id in protected] + [c for c in kept if c.chunk_id not in protected], dropped


def diversify(candidates: Sequence[Candidate], settings: RagSettings, protected: Iterable[int] = ()) -> Tuple[Tuple[Candidate, ...], Tuple[DroppedCandidate, ...]]:
    keep = set(protected)
    kept, dropped = remove_near_duplicates(candidates, settings.quality.near_duplicate_threshold, keep)
    ordered, capped = cap_sections(kept, settings.quality.max_chunks_per_section, keep)
    return tuple(ordered), tuple(dropped + capped)
