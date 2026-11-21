"""Stage 3: Reciprocal Rank Fusion over every ranked list. Ranks are used, never raw scores.

A ranked list is one search method on one query variation. A chunk that appears twice in the same list counts once, at its
best rank. A list a chunk is not in contributes zero. Sums are taken in a fixed order, so the same input always gives
exactly the same numbers.
"""
import math
from typing import Dict, List, Tuple

from app.search.result_fusion.models import FusionGroup


def best_rank_per_list(group: FusionGroup) -> Dict[Tuple[str, str], int]:
    """(query_id, search_method) -> the best (lowest) rank of this chunk in that list."""
    best: Dict[Tuple[str, str], int] = {}
    for appearance in group.appearances:
        key = (appearance.query_id, appearance.search_method)
        best[key] = min(best.get(key, appearance.rank), appearance.rank)
    return best


def method_contributions(group: FusionGroup, k: int) -> Dict[str, float]:
    """search_method -> sum of 1 / (k + rank) over that method's lists (one per query variation)."""
    parts: Dict[str, List[float]] = {}
    for (_query_id, method), rank in sorted(best_rank_per_list(group).items()):
        parts.setdefault(method, []).append(1.0 / (k + rank))
    return {method: math.fsum(values) for method, values in sorted(parts.items())}


def rrf_score(group: FusionGroup, k: int) -> float:
    """The chunk's total RRF score. Also its 'contribution potential' when exact duplicates compete."""
    return math.fsum(1.0 / (k + rank) for _key, rank in sorted(best_rank_per_list(group).items()))


def rank_order_key(group: FusionGroup):
    """Best score first; ties go to the better best-rank, then to the lower chunk id (always the same order)."""
    return (-group.rrf_score, group.best_rank, group.chunk_id)


def apply_rrf(groups: List[FusionGroup], k: int) -> List[FusionGroup]:
    for group in groups:
        group.rrf_score = rrf_score(group, k)
        group.method_scores = method_contributions(group, k)
    return sorted(groups, key=rank_order_key)
