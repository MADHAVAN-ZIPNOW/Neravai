"""The calls the document lifecycle makes into the RAG cache (rag/cache/lifecycle.py). They are imported on use, so the ingestion workers do not load the RAG
code until a document is actually deleted or activated, and they never raise: a cache problem must not fail a document operation."""
import logging
from typing import Iterable, Optional

logger = logging.getLogger("rag.cache")


def document_deleted(document_id: int) -> None:
    """After a document and all its versions were removed from the database (committed)."""
    try:
        from app.rag.cache import lifecycle
        lifecycle.document_deleted(document_id)
    except Exception as error:  # noqa: BLE001
        logger.error("rag.cache lifecycle_hook_failed hook=document_deleted error=%s", type(error).__name__)


def version_activated(document_id: int, version_id: Optional[int] = None, archived_version_ids: Iterable[int] = ()) -> None:
    """After a version became the document's live version (committed): an update, a re-run, or an older/archived version back in use."""
    try:
        from app.rag.cache import lifecycle
        lifecycle.version_activated(document_id, version_id, archived_version_ids)
    except Exception as error:  # noqa: BLE001
        logger.error("rag.cache lifecycle_hook_failed hook=version_activated error=%s", type(error).__name__)


def everything_changed(reason: str = "explicit") -> None:
    """After every document was removed at once ("start fresh"), or when access rules changed for everyone."""
    try:
        from app.rag.cache import lifecycle
        lifecycle.everything_changed(reason)
    except Exception as error:  # noqa: BLE001
        logger.error("rag.cache lifecycle_hook_failed hook=everything_changed error=%s", type(error).__name__)


def graph_changed(document_ids: Iterable[int]) -> None:
    """After a knowledge-graph batch was committed AND really changed graph data (the graph revision moved): the entries that depend on these documents go."""
    try:
        from app.rag.cache import lifecycle
        lifecycle.graph_changed(document_ids)
    except Exception as error:  # noqa: BLE001
        logger.error("rag.cache lifecycle_hook_failed hook=graph_changed error=%s", type(error).__name__)
