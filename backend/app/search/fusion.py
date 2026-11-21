"""Reciprocal Rank Fusion of the dense and the lexical result lists. Pure code, no database."""
from typing import Dict, List

from app.search.config import RRF_K


def reciprocal_rank_fusion(dense: List[dict], sparse: List[dict], top_k: int, k: int = RRF_K) -> List[dict]:
    """One ranked list. A chunk's score is the sum of 1 / (k + rank) over the lists it appears in (ranks start at 1).

    Chunks are matched by chunk id, so each appears once. Ties go to the chunk ranked best in either list, then by id.
    """
    merged: Dict[int, dict] = {}
    for source, scores in ((dense, ("dense_rank", "dense_score")), (sparse, ("bm25_rank", "bm25_score"))):
        for rank, hit in enumerate(source, start=1):
            entry = merged.setdefault(hit["chunk_id"], {
                **{key: value for key, value in hit.items() if key != "score"},
                "dense_rank": None, "dense_score": None, "bm25_rank": None, "bm25_score": None, "rrf_score": 0.0,
            })
            entry[scores[0]], entry[scores[1]] = rank, hit["score"]
            entry["rrf_score"] += 1.0 / (k + rank)
    ranked = sorted(merged.values(), key=lambda e: (-e["rrf_score"], min(r for r in (e["dense_rank"], e["bm25_rank"]) if r), e["chunk_id"]))
    return ranked[:top_k]
