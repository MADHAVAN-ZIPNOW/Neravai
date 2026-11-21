"""Search settings, read from the environment at call time so they can be changed without code edits."""
import os

from app.core.config import settings

DEFAULT_TOP_K = 10
MAX_TOP_K = 100
DEFAULT_CANDIDATES = 50  # hybrid: how many hits each of the two searches contributes before fusion
MAX_CANDIDATES = 200
RRF_K = 60


class SearchConfigError(Exception):
    """A search method cannot run (disabled, not indexed, or set up with the wrong sizes)."""


def _flag(name: str) -> bool:
    return os.environ.get(name, "false").strip().lower() in ("1", "true", "yes", "on")


def colbert_enabled() -> bool:
    return _flag("SEARCH_COLBERT_ENABLED")


def multivector_enabled() -> bool:
    return _flag("SEARCH_MULTIVECTOR_ENABLED")


def colbert_model() -> str:
    return os.environ.get("COLBERT_MODEL", settings.embedding_model)


def colbert_dim() -> int:
    return int(os.environ.get("COLBERT_DIM", "128"))


def colbert_max_tokens() -> int:
    return int(os.environ.get("COLBERT_MAX_TOKENS", "512"))


def colbert_query_prefix() -> str:
    return os.environ.get("COLBERT_QUERY_PREFIX", "query: ")


def colbert_doc_prefix() -> str:
    return os.environ.get("COLBERT_DOC_PREFIX", "passage: ")


def colbert_projection_seed() -> int:
    return int(os.environ.get("COLBERT_PROJECTION_SEED", "13"))


def colbert_hits_per_token() -> int:
    """Nearest token vectors fetched for each query token when picking candidate chunks."""
    return int(os.environ.get("COLBERT_HITS_PER_TOKEN", "40"))


def colbert_max_candidates() -> int:
    """Chunks that get the exact MaxSim score."""
    return int(os.environ.get("COLBERT_MAX_CANDIDATES", "100"))
