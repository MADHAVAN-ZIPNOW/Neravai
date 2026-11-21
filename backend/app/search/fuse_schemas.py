"""Request and response shapes of POST /api/search/results/fuse."""
from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from app.search.result_fusion.settings import DEFAULT_TOP_K, MAX_TOP_K
from app.search.schemas import FiltersIn

KNOWN_METHODS = ("dense", "bm25", "metadata_dense", "metadata_bm25", "colbert", "multivector")
ALIASES = {
    "sparse": "bm25", "metadata_sparse": "metadata_bm25", "multi_vector": "multivector", "multi-vector": "multivector",
    "metadata-dense": "metadata_dense", "metadata-bm25": "metadata_bm25",
    "metadata_filtered_dense": "metadata_dense", "metadata_filtered_bm25": "metadata_bm25",
}
MAX_VARIATIONS = 10
MAX_RESULTS_PER_LIST = 1000


class RankedItem(BaseModel):
    """One entry of one ranked list. Send `chunk_id` (document_chunks.id), or a multi-vector `vector_id`."""
    search_method: str
    chunk_id: Optional[Union[int, str]] = None
    vector_id: Optional[Union[int, str]] = None
    rank: int = Field(..., ge=1, description="1 = best in this list")
    raw_score: Optional[float] = Field(None, description="kept for the record; fusion uses ranks only")

    @field_validator("search_method")
    @classmethod
    def known_method(cls, value: str) -> str:
        name = ALIASES.get(value.strip().lower(), value.strip().lower())
        if name not in KNOWN_METHODS:
            hint = " (hybrid is already fused: send its dense and bm25 lists instead)" if name == "hybrid" else ""
            raise ValueError(f"unknown search_method '{value}'; use one of {', '.join(KNOWN_METHODS)}{hint}")
        return name


class QueryVariationIn(BaseModel):
    query_id: str = Field(..., min_length=1, max_length=64)
    results: List[RankedItem] = Field(default_factory=list, max_length=MAX_RESULTS_PER_LIST)
    retrieved_at: Optional[datetime] = Field(None, description="when this query was run; defaults to now")


class FuseRequest(BaseModel):
    query_variations: List[QueryVariationIn] = Field(default_factory=list, max_length=MAX_VARIATIONS)
    top_k: int = Field(DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)
    filters: FiltersIn = Field(default_factory=FiltersIn)
    enable_near_duplicate_suppression: Optional[bool] = Field(
        None, description="false switches it off for this request; it cannot switch on what FUSION_NEAR_DUP_ENABLED turns off")

    @model_validator(mode="after")
    def query_ids_are_unique(self) -> "FuseRequest":
        ids = [v.query_id for v in self.query_variations]
        if len(ids) != len(set(ids)):
            raise ValueError("query_id must be different for every query variation")
        return self


class FuseResponse(BaseModel):
    results: List[Dict[str, Any]]
    total_unique_chunks: int
    total_input_results: int
    duplicate_groups: List[Dict[str, Any]]
    suppressed_duplicates: List[Dict[str, Any]]
    trace_id: str
    stats: Dict[str, Any]
