"""Test helpers for result fusion: made-up chunks and an in-memory repository (no database)."""
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional, Sequence

import numpy as np

from app.search.result_fusion.models import ChunkRecord, RawResult
from app.search.result_fusion.service import QueryVariation, ResultFusionService
from app.search.result_fusion.settings import FusionSettings

NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)
LIVE = "e5-base-v1"


def words(prefix: str, count: int = 60) -> str:
    """Distinct made-up words, so two texts built from different prefixes share nothing."""
    return " ".join(f"{prefix}{i}" for i in range(count))


def alpha_words(seed: str, count: int = 100) -> str:
    """Distinct made-up words made only of letters (no digits, which the near-duplicate number guard would notice)."""
    def spell(number: int) -> str:
        letters = ""
        while True:
            letters = chr(97 + number % 26) + letters
            number //= 26
            if number == 0:
                return letters
    return " ".join(f"{seed}{spell(i)}" for i in range(count))


def make_chunk(chunk_id: int, content: str, document_id: int = 1, pages=(1, 1), version: int = 1, age_days: int = 0,
               tag: str = LIVE, status: str = "ACTIVE", content_hash: Optional[str] = "stored", **metadata) -> ChunkRecord:
    return ChunkRecord(chunk_id=chunk_id, document_id=document_id, document_version_id=document_id * 10 + version,
                       content=content, content_hash=content_hash, embedding_model_version=tag, page_start=pages[0],
                       page_end=pages[1], section_title=None, metadata={"folder_path": f"clients/doc{document_id}", **metadata},
                       version_number=version, version_status=status, version_created_at=NOW - timedelta(days=age_days))


class FakeRepository:
    """Serves chunks from a dict. Like the real one it hides chunks outside the user's access scope, unless leaky=True
    (to test the final check, which must hold even if something reaches fusion that should not)."""

    def __init__(self, chunks: Iterable[ChunkRecord], vectors: Optional[Dict[int, Sequence[float]]] = None,
                 vector_ids: Optional[Dict[int, int]] = None, leaky: bool = False) -> None:
        self.chunks = {c.chunk_id: c for c in chunks}
        self.vectors = {k: np.asarray(v, dtype=np.float32) for k, v in (vectors or {}).items()}
        self.vector_ids, self.leaky = vector_ids or {}, leaky
        self.calls = {"load_chunks": 0, "load_embeddings": 0}

    def resolve_vector_ids(self, vector_ids):
        return {v: self.vector_ids[v] for v in vector_ids if v in self.vector_ids}

    def load_chunks(self, chunk_ids, filters):
        self.calls["load_chunks"] += 1
        scope = filters.access if filters else None
        found = {}
        for chunk_id in chunk_ids:
            chunk = self.chunks.get(chunk_id)
            if chunk is None:
                continue
            if not self.leaky and (chunk.embedding_model_version != LIVE or chunk.version_status != "ACTIVE"
                                   or (scope is not None and not scope.allows(chunk.document_id, chunk.metadata))):
                continue
            found[chunk_id] = chunk
        return found

    def load_embeddings(self, chunk_ids):
        self.calls["load_embeddings"] += 1
        return {c: self.vectors[c] for c in chunk_ids if c in self.vectors}


def lists(query_id: str, **by_method) -> QueryVariation:
    """lists('q1', dense=[5, 7], bm25=[7]) -> chunk 5 is rank 1 and chunk 7 rank 2 in dense, chunk 7 rank 1 in bm25."""
    results = [RawResult(query_id=query_id, search_method=method, rank=rank, raw_score=1.0 / rank, retrieved_at=NOW,
                         chunk_id=chunk_id) for method, ids in by_method.items() for rank, chunk_id in enumerate(ids, start=1)]
    return QueryVariation(query_id, results)


def service(chunks, settings: Optional[FusionSettings] = None, **repository_args) -> ResultFusionService:
    return ResultFusionService(FakeRepository(chunks, **repository_args), settings or FusionSettings())


def comparable(outcome) -> dict:
    """Everything that must be the same for the same input (the trace id is new for every run)."""
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k not in ("trace_id", "latency_ms")}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    return strip({"results": outcome.results, "unique": outcome.total_unique_chunks, "input": outcome.total_input_results,
                  "groups": outcome.duplicate_groups, "suppressed": outcome.suppressed_duplicates, "stats": outcome.stats})
