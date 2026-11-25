"""Stage 3: Reciprocal Rank Fusion over every ranked list. Ranks are used, never raw scores.

A ranked list is one search method on one query variation. A chunk that appears twice in the same list counts once, at its
best rank. A list a chunk is not in contributes zero. Sums are taken in a fixed order, so the same input always gives
exactly the same numbers.
"""
import math
from typing import Dict, List, Mapping, Optional, Tuple

from app.search.result_fusion.models import FusionGroup


def best_rank_per_list(group: FusionGroup) -> Dict[Tuple[str, str], int]:
    """(query_id, search_method) -> the best (lowest) rank of this chunk in that list."""
    best: Dict[Tuple[str, str], int] = {}
    for appearance in group.appearances:
        key = (appearance.query_id, appearance.search_method)
        best[key] = min(best.get(key, appearance.rank), appearance.rank)
    return best


def method_contributions(group: FusionGroup, k: int, weights: Optional[Mapping[str, float]] = None) -> Dict[str, float]:
    """search_method -> sum of 1 / (k + rank) over that method's lists (one per query variation). `weights` scales a method's share (the KG's
    is low); with no weights the values are exactly the unweighted ones."""
    parts: Dict[str, List[float]] = {}
    for (_query_id, method), rank in sorted(best_rank_per_list(group).items()):
        share = 1.0 / (k + rank)
        parts.setdefault(method, []).append(share * weights[method] if weights and method in weights else share)
    return {method: math.fsum(values) for method, values in sorted(parts.items())}


def rrf_score(group: FusionGroup, k: int, weights: Optional[Mapping[str, float]] = None) -> float:
    """The chunk's total RRF score. Also its 'contribution potential' when exact duplicates compete."""
    if not weights:
        return math.fsum(1.0 / (k + rank) for _key, rank in sorted(best_rank_per_list(group).items()))
    return math.fsum(weights.get(method, 1.0) / (k + rank) for (_query, method), rank in sorted(best_rank_per_list(group).items()))


def rank_order_key(group: FusionGroup):
    """Best score first; ties go to the better best-rank, then to the lower chunk id (always the same order)."""
    return (-group.rrf_score, group.best_rank, group.chunk_id)


def protect_top_ranked(ranked: List[FusionGroup], k: int, protect_top: int, weights: Mapping[str, float]) -> List[FusionGroup]:
    """Keep the strongest evidence exactly where it is. The top `protect_top` POSITIONS of the unweighted ranking (what the ranking would be without the
    weighted lists, i.e. the graph) stay in front, in that order; the weighted lists can only reorder what is left below them. So a graph corroboration
    can never lift a weaker chunk above, or push a graph-only chunk in among, the protected results.
    If no weighted list contributed anything, nothing is reordered at all: the result is exactly the unweighted ranking."""
    if not any(a.search_method in weights for g in ranked for a in g.appearances):
        return ranked

    def own_best(group: FusionGroup) -> int:
        ranks = [a.rank for a in group.appearances if a.search_method not in weights]
        return min(ranks) if ranks else 10 ** 9

    own = {name: 0.0 for name in weights}
    baseline = sorted(ranked, key=lambda g: (-rrf_score(g, k, own), own_best(g), g.chunk_id))
    protected = baseline[:protect_top]
    taken = {g.chunk_id for g in protected}
    return protected + [g for g in ranked if g.chunk_id not in taken]


def apply_rrf(groups: List[FusionGroup], k: int, weights: Optional[Mapping[str, float]] = None) -> List[FusionGroup]:
    for group in groups:
        group.rrf_score = rrf_score(group, k, weights)
        group.method_scores = method_contributions(group, k, weights)
    return sorted(groups, key=rank_order_key)
