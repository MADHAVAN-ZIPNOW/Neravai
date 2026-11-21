"""Fakes for the A6 tests: one small in-memory "database" that every part of the answer path reads, so a change (a chunk going non-live, an
access rule, new content) is seen consistently by retrieval, fusion, the citation check, the live-version fingerprint and the cache
revalidation. All text is invented."""
import hashlib
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Sequence

from app.rag.cache.keys import KeyBuilder
from app.rag.cache.live_state import LiveChunk
from app.rag.cache.manager import CacheManager
from app.rag.metrics import RagMetrics
from app.rag.models import RagRequest, RetrievalResult, SearchRun, UserScope
from app.rag.observability.tracing import Tracer
from app.rag.service import RagService
from app.search.access import UNRESTRICTED, AccessScope
from app.search.result_fusion.service import FusionOutcome
from tests.rag_answer_helpers import FakeLlm, WordCounter, claim, model_json, settings

# distinctive invented words: if one of them shows up in a log, trace, metric or cache entry, text has leaked
SECRET_QUESTION = "When did Zephyrine Quillfeather file the Brontide writ petition?"
SECRET_SOURCE_1 = "Zephyrine Quillfeather filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025 before the Marrowvale bench."
SECRET_SOURCE_2 = "The Brontide respondents opposed the Quillfeather petition and the Marrowvale registry listed it on 03.04.2025."
SECRET_QUOTE = "filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025"
SECRET_CLAIM = "Zephyrine Quillfeather filed the Brontide petition on 14.02.2025 (Glimmerstone)."
SECRETS = ("Zephyrine", "Quillfeather", "Brontide", "Marrowvale", "Glimmerstone", "14.02.2025", "4321", "03.04.2025")


@dataclass
class Row:
    chunk_id: int
    document_id: int
    version_id: int
    content: str
    folder: str = "clients/zephyr/case1"
    live: bool = True
    version_number: int = 1
    page_start: int = 1
    page_end: int = 1
    section: str = "FACTS"


class FakeDb:
    """Live chunks, scope- and filter-aware, with a fingerprint like PostgresLiveState's (changes with any live chunk change)."""

    def __init__(self, rows: Sequence[Row] = ()) -> None:
        self.rows: Dict[int, Row] = {r.chunk_id: r for r in (rows or default_rows())}
        self.fingerprint_fails = False
        self.checker_fails = False
        self.searches = 0
        self.checks: List[Any] = []

    # ---- the world changes ----
    def set(self, chunk_id: int, **changes: Any) -> None:
        self.rows[chunk_id] = replace(self.rows[chunk_id], **changes)

    def swap_content_quietly(self, chunk_id: int, content: str) -> None:
        """Change text without changing ids (something ingestion never does): only revalidation can notice."""
        self.rows[chunk_id] = replace(self.rows[chunk_id], content=content)

    # ---- what the answer path asks ----
    def allowed(self, row: Row, filters: Any) -> bool:
        access = getattr(filters, "access", None) if not isinstance(filters, AccessScope) else filters
        if not row.live:
            return False
        if access is not None and not access.allows(row.document_id, {"folder_path": row.folder}):
            return False
        ids = getattr(filters, "document_ids", ()) or ()
        return not ids or row.document_id in ids

    def fingerprint(self) -> str:
        if self.fingerprint_fails:
            raise ConnectionError("database down")
        live = sorted((r.chunk_id, r.version_id) for r in self.rows.values() if r.live)
        return hashlib.sha256(repr(live).encode()).hexdigest()

    def live_chunks(self, pairs, filters) -> Dict[int, LiveChunk]:
        if self.checker_fails:
            raise ConnectionError("database down")
        pairs = list(pairs)
        self.checks.append((pairs, filters))
        out = {}
        for chunk_id, version_id in pairs:
            row = self.rows.get(chunk_id)
            if row and row.version_id == version_id and self.allowed(row, filters):
                out[chunk_id] = LiveChunk(chunk_id, row.document_id, row.version_id, row.version_number, row.page_start, row.page_end,
                                          row.section, row.content)
        return out

    def visible(self, pairs, scope) -> set:
        return {cid for cid, vid in pairs if cid in self.rows and self.rows[cid].version_id == vid and self.allowed(self.rows[cid], scope)}

    def run(self, plan: Any, trace_id: str) -> RetrievalResult:
        """The orchestrator: every live chunk the plan's hard filters allow, with ids (as the real searches return)."""
        self.searches += 1
        hits = tuple({"chunk_id": r.chunk_id, "document_id": r.document_id, "document_version_id": r.version_id, "score": 1.0 / r.chunk_id}
                     for r in sorted(self.rows.values(), key=lambda r: r.chunk_id) if self.allowed(r, plan.hard_filters))
        return RetrievalResult(lists={"q0": {"dense": hits}}, runs=(SearchRun(method="dense", status="ok", hit_count=len(hits), latency_ms=3.0),))

    def fuse(self, variations, top_k: int, filters) -> FusionOutcome:
        """Like the real fusion: reloads each chunk with the hard filters and scope, so a non-live or forbidden chunk is dropped."""
        ids = []
        for variation in variations:
            for raw in variation.results:
                if raw.chunk_id not in ids:
                    ids.append(raw.chunk_id)
        results = []
        for chunk_id in ids:
            row = self.rows.get(chunk_id)
            if row and self.allowed(row, filters):
                results.append({"chunk_id": row.chunk_id, "document_id": row.document_id, "document_version_id": row.version_id,
                                "version_number": row.version_number, "content": row.content, "metadata": {"document_type": "petition"},
                                "page_start": row.page_start, "page_end": row.page_end, "section_title": row.section,
                                "rrf_score": 1.0 / chunk_id, "search_methods": ["dense"], "query_ids": ["q0"]})
        return FusionOutcome(results=results, total_unique_chunks=len(results), total_input_results=len(results), duplicate_groups=[],
                             suppressed_duplicates=[], trace_id="fusion")


def default_rows() -> List[Row]:
    return [Row(1, 1, 10, SECRET_SOURCE_1), Row(2, 2, 20, SECRET_SOURCE_2, section="ORDER")]


GOOD = model_json([claim(SECRET_CLAIM, ["S1"], SECRET_QUOTE)])


class CaptureExporter:
    def __init__(self) -> None:
        self.traces: List[Any] = []

    def export(self, trace) -> None:
        self.traces.append(trace)


def cache_config(**changes: Any):
    ops = {"cache_enabled": True, "query_cache_enabled": True, "answer_cache_enabled": True, **changes.pop("ops", {})}
    return settings(ops=ops, **changes)


def keys_for(config, **changes: Any) -> KeyBuilder:
    base = {"secret": b"k" * 32, "prompts": {"answer": "v1:aaaa", "query_intelligence": "v1:bbbb"}, "embedding_tag": lambda: "e5-base-v1",
            "policy": lambda: "policy-1"}
    return KeyBuilder(config, **{**base, **changes})


def build(db: Optional[FakeDb] = None, llm: Any = None, config: Any = None, metrics: Optional[RagMetrics] = None,
          exporter: Optional[CaptureExporter] = None, manager: Optional[CacheManager] = None, **service_args: Any) -> RagService:
    db = db or FakeDb()
    config = config or cache_config()
    metrics = metrics or RagMetrics()
    manager = manager or (CacheManager(config, metrics, keys=keys_for(config), live_state=db, checker=db)
                          if config.ops.query_cache_on or config.ops.answer_cache_on else None)
    tracer = Tracer(True, [exporter]) if exporter is not None else None
    return RagService(config, counter=WordCounter(), llm=llm or FakeLlm(GOOD), orchestrator=db, fuse=db.fuse, visibility=db, metrics=metrics,
                      cache=manager, tracer=tracer, **service_args)


def user(name: str = "asha", role: str = "viewer", access: AccessScope = UNRESTRICTED) -> UserScope:
    return UserScope(username=name, role=role, access=access)


def ask(svc: RagService, question: str = SECRET_QUESTION, who: Optional[UserScope] = None, filters: Optional[dict] = None):
    return svc.answer(RagRequest(question=question, filters=filters or {}), who or user())
