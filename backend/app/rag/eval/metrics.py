"""Retrieval metrics. Pure functions: a ranked list of chunk ids against graded relevance {chunk_id: grade 1 or 2}."""
import math
import random
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.rag.eval.settings import EvalSettings
from app.search.result_fusion.text import content_fingerprint, jaccard, normalize_text, shingles

Ranked = Sequence[int]
Relevance = Dict[int, int]


def recall_at_k(ranked: Ranked, relevant: Relevance, k: int) -> float:
    """Share of the relevant chunks that appear in the top k."""
    return len(set(ranked[:k]) & set(relevant)) / len(relevant) if relevant else 0.0


def precision_at_k(ranked: Ranked, relevant: Relevance, k: int) -> float:
    """Share of the top k that is relevant (the denominator is k even when fewer were returned)."""
    return len(set(ranked[:k]) & set(relevant)) / k


def reciprocal_rank(ranked: Ranked, relevant: Relevance) -> float:
    for position, chunk_id in enumerate(ranked, start=1):
        if chunk_id in relevant:
            return 1.0 / position
    return 0.0


def hit_rate_at_k(ranked: Ranked, relevant: Relevance, k: int) -> float:
    return 1.0 if set(ranked[:k]) & set(relevant) else 0.0


def ndcg_at_k(ranked: Ranked, relevant: Relevance, k: int) -> float:
    """Graded nDCG with gain 2^grade - 1, so a grade-2 chunk counts three times a grade-1 chunk."""
    gain = lambda grade: 2 ** grade - 1  # noqa: E731
    dcg = sum(gain(relevant.get(c, 0)) / math.log2(i + 1) for i, c in enumerate(ranked[:k], start=1) if c in relevant)
    ideal = sorted(relevant.values(), reverse=True)[:k]
    idcg = sum(gain(g) / math.log2(i + 1) for i, g in enumerate(ideal, start=1))
    return dcg / idcg if idcg else 0.0


def page_coverage(required: Iterable[Tuple[str, int]], returned: Iterable[Tuple[str, int, int]]) -> Optional[float]:
    """Share of the required (document key, page) pairs touched by a returned chunk (key, first page, last page)."""
    required = set(required)
    if not required:
        return None
    returned = list(returned)
    return sum(1 for key, page in required if any(k == key and a <= page <= b for k, a, b in returned)) / len(required)


def entity_coverage(entities: Sequence[str], texts: Iterable[str]) -> Optional[float]:
    """Share of the required entities (as normalised text) found in the returned chunk texts and metadata."""
    if not entities:
        return None
    haystack = " ".join(normalize_text(t) for t in texts)
    return sum(1 for e in entities if normalize_text(e) and normalize_text(e) in haystack) / len(entities)


def duplicate_rates(texts: Sequence[str], near_threshold: float = 0.95, shingle_words: int = 3) -> Dict[str, float]:
    """Share of the list that repeats an earlier item exactly, or nearly (word-shingle overlap at or above the threshold)."""
    if not texts:
        return {"exact": 0.0, "near": 0.0}
    seen_hashes, seen_shingles, exact, near = set(), [], 0, 0
    for text in texts:
        digest, grams = content_fingerprint(text), shingles(text, shingle_words)
        if digest and digest in seen_hashes:
            exact += 1
        elif grams and any(jaccard(grams, other) >= near_threshold for other in seen_shingles):
            near += 1
        if digest:
            seen_hashes.add(digest)
        seen_shingles.append(grams)
    return {"exact": exact / len(texts), "near": near / len(texts)}


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (q in 0..100); 0.0 for no data."""
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def mean_with_interval(values: Sequence[float], settings: Optional[EvalSettings] = None) -> Dict[str, float]:
    """Mean with a bootstrap 95% interval (seeded, so repeatable) and the sample size."""
    settings = settings or EvalSettings()
    n = len(values)
    if n == 0:
        return {"mean": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0}
    mean = sum(values) / n
    if n == 1:
        return {"mean": mean, "ci_low": mean, "ci_high": mean, "n": 1}
    rng = random.Random(settings.bootstrap_seed)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(settings.bootstrap_samples))
    return {"mean": mean, "ci_low": means[int(0.025 * len(means))], "ci_high": means[int(0.975 * len(means)) - 1], "n": n}


def paired_difference(a: Sequence[float], b: Sequence[float], settings: Optional[EvalSettings] = None) -> Dict[str, float]:
    """Mean of (b - a) over the same questions, with a paired bootstrap 95% interval."""
    return mean_with_interval([y - x for x, y in zip(a, b)], settings)


def question_metrics(ranked: Ranked, relevant: Relevance, top_k: int = 20) -> Dict[str, float]:
    """All rank-based metrics for one question and one ranked list."""
    return {
        "recall@5": recall_at_k(ranked, relevant, 5), "recall@10": recall_at_k(ranked, relevant, 10),
        "recall@20": recall_at_k(ranked, relevant, min(20, top_k)),
        "precision@5": precision_at_k(ranked, relevant, 5), "precision@10": precision_at_k(ranked, relevant, 10),
        "mrr": reciprocal_rank(ranked, relevant), "ndcg@10": ndcg_at_k(ranked, relevant, 10),
        "hit_rate@10": hit_rate_at_k(ranked, relevant, 10),
    }
