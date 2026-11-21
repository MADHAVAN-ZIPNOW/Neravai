"""What the evaluator knows about the data independently of the pipeline, and the faults it can inject.

The oracle reads chunks WITHOUT the live or access filters, so it can say of any chunk the pipeline produced whether it is live (ACTIVE
version, live embedding tag) and whether the question's own scope allows it. The pipeline is never trusted to report that about itself:
an evaluation run that sent a wider scope, or a cache that skipped revalidation, is caught here.
"""
import contextlib
from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, Optional, Protocol, Set, Tuple

from app.db.chunks_repo import live_tag
from app.rag.answer_eval.schema import EvidenceRef
from app.rag.generation.ollama_llm import LlmReply, LlmUnavailable
from app.rag.models import RetrievalResult, SearchRun
from app.search.access import AccessScope

RETIRED_FOLDER = "eval/moved-out-of-scope"
FACTS_SQL = (
    "SELECT c.id, c.document_id, d.logical_key, c.document_version_id, c.start_page, c.end_page, c.section_title, c.content, c.metadata, "
    "(c.embedding_model_version = %(tag)s AND v.version_status = 'ACTIVE' AND d.active_version_id = v.id) AS live "
    "FROM document_chunks c JOIN document_versions v ON v.id = c.document_version_id JOIN documents d ON d.id = c.document_id "
    "WHERE c.id = ANY(%(ids)s)")


@dataclass(frozen=True)
class ChunkFacts:
    chunk_id: int
    document_id: int
    document_key: str
    version_id: int
    live: bool
    folder: str
    page_start: int
    page_end: int
    section: Optional[str]
    language: str
    case_numbers: Tuple[str, ...] = ()
    key: str = ""  # the seed chunk key (invented corpus), else ""
    content: str = field(default="", repr=False)

    def authorized(self, access: AccessScope) -> bool:
        return access.allows(self.document_id, {"folder_path": self.folder, "case_numbers": list(self.case_numbers)})

    def usable_by(self, access: AccessScope) -> bool:
        return self.live and self.authorized(access)


class Oracle(Protocol):
    def facts(self, chunk_ids: Iterable[int]) -> Dict[int, ChunkFacts]: ...

    def resolve(self, ref: EvidenceRef) -> Set[int]: ...

    def move_out_of_scope(self, document_id: int) -> None: ...

    def restore(self, document_id: int) -> None: ...


class PostgresOracle:
    """For the throwaway database. `keys` maps seed chunk keys to chunk ids (from seed.load_corpus); lawyer refs resolve by pages and quote."""

    def __init__(self, conn, keys: Optional[Dict[str, int]] = None) -> None:
        self.conn, self.keys = conn, dict(keys or {})
        self.names = {chunk_id: key for key, chunk_id in self.keys.items()}
        self.moved: Dict[int, Dict[int, str]] = {}

    def facts(self, chunk_ids: Iterable[int]) -> Dict[int, ChunkFacts]:
        ids = sorted({int(i) for i in chunk_ids})
        if not ids:
            return {}
        out = {}
        for row in self.conn.execute(FACTS_SQL, {"tag": live_tag(), "ids": ids}).fetchall():
            meta = row["metadata"] or {}
            out[row["id"]] = ChunkFacts(row["id"], row["document_id"], row["logical_key"], row["document_version_id"], bool(row["live"]),
                                        str(meta.get("folder_path") or ""), row["start_page"], row["end_page"], row["section_title"],
                                        str(meta.get("language") or "unknown"), tuple(meta.get("case_numbers") or ()),
                                        self.names.get(row["id"], ""), row["content"])
        return out

    def resolve(self, ref: EvidenceRef) -> Set[int]:
        if ref.chunk and ref.chunk in self.keys:
            return {self.keys[ref.chunk]}
        from app.rag.eval.golden import RelevanceLabel
        from app.rag.eval.labels import resolve_label

        pages = ref.pages or (1, 10_000)
        found, _ = resolve_label(self.conn, RelevanceLabel(document_key=ref.document, page_start=pages[0], page_end=pages[1],
                                                           evidence_quote=ref.quote))
        return set(found)

    def move_out_of_scope(self, document_id: int) -> None:
        """Re-file a document's chunks under another folder, IN PLACE (ids, versions and the live-state fingerprint stay the same), so only
        the cache's read-time revalidation can notice that the asking user may no longer see it. Throwaway database only."""
        rows = self.conn.execute("SELECT id, metadata->>'folder_path' AS folder FROM document_chunks WHERE document_id = %s",
                                 (document_id,)).fetchall()
        self.moved[document_id] = {r["id"]: r["folder"] for r in rows}
        self.conn.execute("UPDATE document_chunks SET metadata = jsonb_set(metadata, '{folder_path}', to_jsonb(%s::text)) WHERE document_id = %s",
                          (RETIRED_FOLDER, document_id))

    def restore(self, document_id: int) -> None:
        for chunk_id, folder in self.moved.pop(document_id, {}).items():
            self.conn.execute("UPDATE document_chunks SET metadata = jsonb_set(metadata, '{folder_path}', to_jsonb(%s::text)) WHERE id = %s",
                              (folder, chunk_id))


# ---- injected faults (for the 'unavailable' questions) ----

class FaultyLlm:
    """The answer model, or a model that is down."""

    def __init__(self, inner) -> None:
        self.inner, self.down = inner, False
        self.model = getattr(inner, "model", "unknown")

    def chat(self, messages, schema) -> LlmReply:
        if self.down:
            raise LlmUnavailable("injected by the evaluation")
        return self.inner.chat(messages, schema)


class FaultyOrchestrator:
    """The retrieval orchestrator, or one whose every search fails."""

    def __init__(self, inner) -> None:
        self.inner, self.down = inner, False

    def run(self, plan, trace_id: str) -> RetrievalResult:
        if self.down:
            return RetrievalResult(lists={}, runs=(SearchRun(method="dense", status="error", error_type="InjectedFault"),), degraded=True,
                                   unavailable=True, failed_components=("dense",))
        return self.inner.run(plan, trace_id)


@dataclass
class Faults:
    llm: FaultyLlm
    orchestrator: FaultyOrchestrator

    @contextlib.contextmanager
    def injected(self, fault: str) -> Iterator[None]:
        self.llm.down = fault == "generation_unavailable"
        self.orchestrator.down = fault == "retrieval_unavailable"
        try:
            yield
        finally:
            self.llm.down = self.orchestrator.down = False
