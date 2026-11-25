"""Fusion settings. Read from the environment on every request, so a change needs no code edit (and tests can set them)."""
import os
from dataclasses import dataclass, field
from typing import Mapping

DEFAULT_TOP_K = 20
MAX_TOP_K = 100


def _number(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class FusionSettings:
    rrf_k: int = 60
    near_dup_enabled: bool = True  # master switch; a request can only switch it off, never on
    cosine_threshold: float = 0.97  # embedding cosine similarity at or above: near-duplicate
    text_overlap_threshold: float = 0.95  # Jaccard of word shingles at or above: near-duplicate
    overlap_containment_threshold: float = 0.85  # same document + overlapping pages: share of the lower chunk found in the kept one
    shingle_words: int = 3
    number_guard: bool = True  # chunks whose numbers differ (dates, amounts, case numbers) are never near-duplicates
    case_guard: bool = True  # chunks of two known, different case numbers are never near-duplicates
    exact_dedup_scope: str = "any"  # "any" or "same_document": whether identical text in different documents is merged
    max_candidates: int = 500  # fused chunks examined at most (only the top of the list can reach top_k)
    max_input_results: int = 10_000
    method_weights: Mapping[str, float] = field(default_factory=dict)  # per search method; empty = all count equally (the default)
    protect_top: int = 0  # with weights: results whose best non-weighted rank is within this stay in front, in their own order (0 = off)

    @classmethod
    def from_env(cls) -> "FusionSettings":
        scope = os.environ.get("FUSION_EXACT_DEDUP_SCOPE", "any").strip().lower()
        return cls(
            rrf_k=int(_number("FUSION_RRF_K", 60)),
            near_dup_enabled=_flag("FUSION_NEAR_DUP_ENABLED", True),
            cosine_threshold=_number("FUSION_NEAR_DUP_COSINE", 0.97),
            text_overlap_threshold=_number("FUSION_NEAR_DUP_TEXT_OVERLAP", 0.95),
            overlap_containment_threshold=_number("FUSION_NEAR_DUP_CONTAINMENT", 0.85),
            shingle_words=int(_number("FUSION_SHINGLE_WORDS", 3)),
            number_guard=_flag("FUSION_NEAR_DUP_NUMBER_GUARD", True),
            case_guard=_flag("FUSION_NEAR_DUP_CASE_GUARD", True),
            exact_dedup_scope=scope if scope in ("any", "same_document") else "any",
            max_candidates=int(_number("FUSION_MAX_CANDIDATES", 500)),
            max_input_results=int(_number("FUSION_MAX_INPUT_RESULTS", 10_000)),
        )
