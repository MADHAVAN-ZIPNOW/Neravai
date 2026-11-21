"""What the evaluation runs: the existing search methods and the existing fusion, behind a small interface so tests can use fakes.

Metadata-filtered methods use the question's `required_filters` and exist only for questions that have some. Every search runs as an
unrestricted (admin) scope, so access rules never hide the evidence a lawyer labelled; this is an offline measurement, not a user request.
"""
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Protocol

from app.rag.eval.golden import GoldenQuestion
from app.search import config as search_config
from app.search.access import UNRESTRICTED
from app.search.colbert import colbert_search
from app.search.colbert_encoder import get_encoder
from app.search.dense import dense_search
from app.search.filters import SearchFilters
from app.search.multivector import multivector_search
from app.search.query_embedder import embed_query
from app.search.result_fusion.models import RawResult
from app.search.result_fusion.repository import PostgresFusionRepository
from app.search.result_fusion.service import QueryVariation, ResultFusionService
from app.search.result_fusion.settings import FusionSettings
from app.search.schemas import FiltersIn
from app.search.sparse import sparse_search

BASE_METHODS = ("dense", "bm25")
FILTERED_METHODS = ("metadata_dense", "metadata_bm25")


class RetrievalBackend(Protocol):
    def methods_for(self, question: GoldenQuestion) -> List[str]: ...

    def search(self, question: GoldenQuestion, method: str, top_k: int) -> List[dict]: ...

    def fuse(self, lists: Dict[str, List[dict]], top_k: int) -> List[dict]: ...


class PostgresBackend:
    def __init__(self, conn, embed: Callable = embed_query, fusion_settings: Optional[FusionSettings] = None) -> None:
        self.conn, self.embed = conn, embed
        self.fusion_settings = fusion_settings or FusionSettings.from_env()
        self._keys: Dict[int, str] = {}
        self._vectors: Dict[str, object] = {}

    def methods_for(self, question: GoldenQuestion) -> List[str]:
        methods = list(BASE_METHODS) + (list(FILTERED_METHODS) if question.required_filters else [])
        if search_config.colbert_enabled():
            methods.append("colbert")
        if search_config.multivector_enabled():
            methods.append("multivector")
        return methods

    def _vector(self, question: GoldenQuestion):
        if question.question_id not in self._vectors:
            self._vectors[question.question_id] = self.embed(question.question)
        return self._vectors[question.question_id]

    def _filters(self, question: GoldenQuestion, filtered: bool) -> SearchFilters:
        if not filtered:
            return SearchFilters(access=UNRESTRICTED)
        return FiltersIn(**question.required_filters).to_filters(UNRESTRICTED)

    def search(self, question: GoldenQuestion, method: str, top_k: int) -> List[dict]:
        filtered = method in FILTERED_METHODS
        filters = self._filters(question, filtered)
        if method in ("dense", "metadata_dense"):
            hits = dense_search(self.conn, self._vector(question), filters, top_k)
        elif method in ("bm25", "metadata_bm25"):
            hits = sparse_search(self.conn, question.question, filters, top_k)
        elif method == "colbert":
            hits = colbert_search(self.conn, get_encoder().encode_query(question.question), filters, top_k)
        elif method == "multivector":
            hits = multivector_search(self.conn, self._vector(question), filters, top_k)
        else:
            raise ValueError(f"unknown method {method}")
        return self._with_keys(hits)

    def fuse(self, lists: Dict[str, List[dict]], top_k: int) -> List[dict]:
        now = datetime.now(timezone.utc)
        raws = [RawResult(query_id="q1", search_method=method, rank=rank, raw_score=hit.get("score"), retrieved_at=now,
                          chunk_id=hit["chunk_id"]) for method, hits in lists.items() for rank, hit in enumerate(hits, start=1)]
        outcome = ResultFusionService(PostgresFusionRepository(self.conn), self.fusion_settings).fuse(
            [QueryVariation("q1", raws)], top_k, SearchFilters(access=UNRESTRICTED), None)
        fused = [{"chunk_id": r["chunk_id"], "document_id": r["document_id"], "start_page": r["page_start"],
                  "end_page": r["page_end"], "content": r["content"], "metadata": r["metadata"], "score": r["rrf_score"]}
                 for r in outcome.results]
        return self._with_keys(fused)

    def _with_keys(self, hits: List[dict]) -> List[dict]:
        missing = {h["document_id"] for h in hits} - set(self._keys)
        if missing:
            for row in self.conn.execute("SELECT id, logical_key FROM documents WHERE id = ANY(%s)", (sorted(missing),)).fetchall():
                self._keys[row["id"]] = row["logical_key"]
        return [{**h, "document_key": self._keys.get(h["document_id"], "")} for h in hits]
