"""Small pgvector helpers shared by the search methods."""
from typing import Sequence

import psycopg

DEFAULT_EF_SEARCH = 40
MAX_EF_SEARCH = 1000


def vector_text(values: Sequence[float]) -> str:
    """pgvector text form, e.g. '[0.1,0.2]'. Works for vector and halfvec."""
    return "[" + ",".join(f"{float(v):.7g}" for v in values) + "]"


def array_text(vectors: Sequence[Sequence[float]]) -> str:
    """A Postgres array literal of vectors, for `::halfvec[]` / `::vector[]`."""
    return "{" + ",".join(f'"{vector_text(v)}"' for v in vectors) + "}"


def tune_hnsw(conn, wanted: int) -> None:
    """For this transaction: look at enough index entries, and keep scanning when filters remove some of them.

    Without iterative scans a filtered query can return fewer rows than asked for even though more match.
    Older pgvector versions do not know the setting; that is fine, the search then just stops early.
    """
    conn.execute("SELECT set_config('hnsw.ef_search', %s, true)",
                 (str(min(MAX_EF_SEARCH, max(DEFAULT_EF_SEARCH, wanted * 2))),))
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('hnsw.iterative_scan', 'strict_order', true)")
    except psycopg.Error:
        pass
