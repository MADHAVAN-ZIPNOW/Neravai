"""Stage 2C: after RRF, suppress near-duplicates, conservatively.

A lower-ranked chunk is suppressed in favour of a higher-ranked kept chunk only when one of these holds:
  near_duplicate_embedding   embedding cosine similarity >= cosine threshold (default 0.97)
  near_duplicate_text        Jaccard overlap of word shingles >= text threshold (default 0.95)
  overlapping_chunk          same document, overlapping pages, and the lower chunk's text is >= containment threshold
                             (default 0.85) inside the kept one, so nothing the lower chunk says is lost
and never when a guard says the two are legally distinct:
  number guard   the chunks contain different numbers (dates, amounts, survey or case numbers)
  case guard     both chunks have a known case number and the numbers differ
Chunks that merely discuss the same topic score far below these thresholds and are all kept.
"""
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Tuple

import numpy as np

from app.search.result_fusion.models import FusionGroup
from app.search.result_fusion.settings import FusionSettings
from app.search.result_fusion.text import containment, jaccard, numbers_of, shingles


@dataclass(frozen=True)
class Match:
    reason: str
    cosine: Optional[float]
    text_overlap: float


def cosine(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> Optional[float]:
    if a is None or b is None:
        return None
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / denominator if denominator else None


def pages_overlap(a: FusionGroup, b: FusionGroup) -> bool:
    return a.chunk.page_start <= b.chunk.page_end and b.chunk.page_start <= a.chunk.page_end


def case_numbers(group: FusionGroup) -> FrozenSet[str]:
    return frozenset(group.chunk.metadata.get("case_numbers") or [])


class Comparer:
    """Compares a candidate with a kept chunk. Per-chunk text features are computed once and reused."""

    def __init__(self, settings: FusionSettings, vectors: Dict[int, np.ndarray]) -> None:
        self.settings, self.vectors = settings, vectors
        self._shingles: Dict[int, FrozenSet[str]] = {}
        self._numbers: Dict[int, List[str]] = {}

    def shingles_of(self, group: FusionGroup) -> FrozenSet[str]:
        if group.chunk_id not in self._shingles:
            self._shingles[group.chunk_id] = shingles(group.chunk.content, self.settings.shingle_words)
        return self._shingles[group.chunk_id]

    def numbers_of(self, group: FusionGroup) -> List[str]:
        if group.chunk_id not in self._numbers:
            self._numbers[group.chunk_id] = numbers_of(group.chunk.content)
        return self._numbers[group.chunk_id]

    def legally_distinct(self, candidate: FusionGroup, kept: FusionGroup) -> bool:
        if self.settings.number_guard and self.numbers_of(candidate) != self.numbers_of(kept):
            return True
        if self.settings.case_guard:
            a, b = case_numbers(candidate), case_numbers(kept)
            return bool(a and b and not (a & b))
        return False

    def compare(self, candidate: FusionGroup, kept: FusionGroup) -> Optional[Match]:
        if candidate.normalized_hash and candidate.normalized_hash == kept.normalized_hash:
            return None  # identical text that stage 2B chose to keep apart (its scope setting): not this stage's call
        if self.legally_distinct(candidate, kept):
            return None
        similarity = cosine(self.vectors.get(candidate.chunk_id), self.vectors.get(kept.chunk_id))
        a, b = self.shingles_of(candidate), self.shingles_of(kept)
        overlap = jaccard(a, b)
        if similarity is not None and similarity >= self.settings.cosine_threshold:
            return Match("near_duplicate_embedding", similarity, overlap)
        if overlap >= self.settings.text_overlap_threshold:
            return Match("near_duplicate_text", similarity, overlap)
        same_document = candidate.chunk.document_id == kept.chunk.document_id
        if same_document and pages_overlap(candidate, kept) and containment(a, b) >= self.settings.overlap_containment_threshold:
            return Match("overlapping_chunk", similarity, overlap)
        return None


def suppress_near_duplicates(ranked: List[FusionGroup], vectors: Dict[int, np.ndarray], settings: FusionSettings,
                             limit: int) -> Tuple[List[FusionGroup], List[dict]]:
    """Walk the RRF order, keeping a chunk unless it is a near-duplicate of one already kept. Stops once `limit` are kept.

    Returns the kept chunks (still in RRF order) and a record for every suppressed one. Each kept chunk lists what it
    replaced in `suppressed`.
    """
    comparer = Comparer(settings, vectors)
    kept: List[FusionGroup] = []
    records: List[dict] = []
    for candidate in ranked:
        if len(kept) >= limit:
            break
        match, representative = None, None
        for earlier in kept:
            match = comparer.compare(candidate, earlier)
            if match:
                representative = earlier
                break
        if not match:
            kept.append(candidate)
            continue
        record = {"chunk_id": candidate.chunk_id, "kept_chunk_id": representative.chunk_id, "reason": match.reason,
                  "cosine_similarity": None if match.cosine is None else round(match.cosine, 4),
                  "text_overlap": round(match.text_overlap, 4)}
        representative.suppressed.append(record)
        records.append(record)
    return kept, records
