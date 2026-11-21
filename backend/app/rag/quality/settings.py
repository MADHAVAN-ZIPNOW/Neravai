"""A5 retrieval-quality settings (RAG_QUALITY_*), validated at start-up with the other RAG settings.

Risky features are OFF by default: neighbour expansion, parent-section expansion, table-aware context, compression and the reranker
(RAG_RERANK_ENABLED in RagSettings). Thresholds are UNTUNED until lawyer-approved golden questions exist.
"""
from typing import Any, Callable, Dict, Mapping

from pydantic import BaseModel, ConfigDict, Field


class QualitySettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    diversity_enabled: bool = True  # near-duplicate removal and section/document diversity ordering (decided by the A5 evaluation)
    near_duplicate_threshold: float = Field(0.8, ge=0.5, le=1.0)  # word-shingle overlap at or above this is a near-duplicate (UNTUNED)
    max_chunks_per_section: int = Field(2, ge=1, le=20)
    neighbor_expansion_enabled: bool = False
    neighbor_window: int = Field(1, ge=1, le=3)  # chunks before and after an anchor
    neighbor_anchors: int = Field(2, ge=1, le=8)  # only the best anchors are expanded
    parent_section_enabled: bool = False
    parent_section_max: int = Field(3, ge=1, le=10)  # most extra chunks taken from an anchor's own section
    table_context_enabled: bool = False
    table_max_rows: int = Field(12, ge=2, le=200)  # a larger table shows only its relevant rows (and its header and total rows)
    compression_enabled: bool = False
    compression_min_sentences: int = Field(3, ge=2, le=50)  # a chunk with fewer sentences is never compressed
    neighbor_min_coverage: float = Field(0.34, ge=0.0, le=1.0)  # share of the question's content words a neighbour must hold (UNTUNED)
    rerank_model: str = "/models/mmarco-mMiniLMv2-L12-H384-v1"
    rerank_top_n: int = Field(20, ge=2, le=100)
    rerank_timeout_ms: int = Field(3000, ge=50, le=60_000)
    rerank_max_chars: int = Field(1500, ge=100, le=10_000)  # chunk text beyond this is not shown to the reranker

    @classmethod
    def parse(cls, environ: Mapping[str, str]) -> Dict[str, Any]:
        values, problems = {}, []
        for name, convert in PARSERS.items():
            raw = environ.get("RAG_QUALITY_" + name.upper())
            if raw is None or not raw.strip():
                continue
            try:
                values[name] = convert(raw.strip())
            except (TypeError, ValueError) as error:
                problems.append(f"RAG_QUALITY_{name.upper()}: cannot read {raw!r} ({error})")
        if problems:
            raise ValueError("; ".join(problems))
        return values


def _bool(raw: str) -> bool:
    if raw.lower() in ("1", "true", "yes", "on"):
        return True
    if raw.lower() in ("0", "false", "no", "off"):
        return False
    raise ValueError("use true or false")


PARSERS: Dict[str, Callable[[str], Any]] = {name: (_bool if field.annotation is bool else field.annotation)
                                            for name, field in QualitySettings.model_fields.items()}
