"""Request and response shapes of the search API."""
from datetime import date as Date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.search.config import DEFAULT_TOP_K, MAX_CANDIDATES, MAX_TOP_K
from app.search.filters import SearchFilters

MAX_QUERY_CHARS = 1000


class FiltersIn(BaseModel):
    """Metadata filters. Empty fields are not applied; all given filters must match."""
    court: Optional[str] = Field(None, max_length=200, description="part of the court name, any case")
    case_number: Optional[str] = Field(None, max_length=60, description="e.g. 'WP 1234/2024' or 'W.P. No. 1234 of 2024'")
    document_type: Optional[str] = Field(None, max_length=60, description="e.g. petition, affidavit, judgment_order")
    language: Optional[Literal["tamil", "english", "mixed"]] = None
    folder: Optional[str] = Field(None, max_length=300, description="part of the folder path")
    date: Optional[Date] = Field(None, description="the document date, exactly")
    date_from: Optional[Date] = None
    date_to: Optional[Date] = None
    document_ids: List[int] = Field(default_factory=list, max_length=200)
    version: Optional[int] = Field(None, ge=1, description="document version number")

    @model_validator(mode="after")
    def check_dates(self) -> "FiltersIn":
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        return self

    def to_filters(self, access: Optional[object] = None) -> SearchFilters:
        return SearchFilters(court=self.court, case_number=self.case_number, document_type=self.document_type,
                             language=self.language, folder=self.folder, date=self.date, date_from=self.date_from,
                             date_to=self.date_to, document_ids=tuple(self.document_ids), version=self.version,
                             access=access)


class SearchRequest(BaseModel):
    query: str = Field(..., max_length=MAX_QUERY_CHARS)
    top_k: int = Field(DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)
    filters: FiltersIn = Field(default_factory=FiltersIn)

    @field_validator("query")
    @classmethod
    def query_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be empty")
        return value.strip()


class SparseRequest(SearchRequest):
    mode: Literal["any", "all", "phrase", "websearch"] = Field(
        "any", description="any: OR of the words; all: every word; phrase: words in order; websearch: quotes, OR, -word")


class HybridRequest(SparseRequest):
    candidates: Optional[int] = Field(None, ge=1, le=MAX_CANDIDATES, description="hits taken from each search before fusion")


class MultiVectorRequest(SearchRequest):
    kinds: List[Literal["chunk", "section", "page", "table"]] = Field(
        default_factory=lambda: ["chunk", "section", "page", "table"])


class SearchResponse(BaseModel):
    method: str
    query: str
    top_k: int
    count: int
    took_ms: int
    results: List[Dict[str, Any]]
