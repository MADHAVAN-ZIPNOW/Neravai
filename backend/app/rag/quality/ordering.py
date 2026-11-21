"""Making an order stick. Evidence selection (retrieval/diversity.select_evidence) sorts candidates by `adjusted_score`, so a stage that decides
the order (the reranker, diversity ordering, expansion, the conflict-first rule) must also say so in the scores, or the next sort undoes it.
The fused RRF `score` is never changed, only `adjusted_score`, which is by definition "the order the later stages follow"."""
from typing import Sequence, Tuple

from app.rag.models import Candidate


def pin_order(candidates: Sequence[Candidate]) -> Tuple[Candidate, ...]:
    """The same candidates, with adjusted scores strictly decreasing in the given order."""
    count = len(candidates)
    return tuple(c.model_copy(update={"adjusted_score": float(count - i)}) for i, c in enumerate(candidates))
