"""Bulk-write embeddings: one binary COPY into a temp table plus one UPDATE, instead of one UPDATE per chunk.

pgvector's binary format for a vector is: int16 dimension, int16 zero, then big-endian float32 values. Writing it
here keeps the database layer free of an extra dependency and avoids formatting every vector as a text literal.
"""
import struct
from typing import Iterable, Sequence, Tuple

import numpy as np

COPY_HEADER = b"PGCOPY\n\xff\r\n\x00" + struct.pack(">ii", 0, 0)  # signature, flags, header-extension length
COPY_TRAILER = struct.pack(">h", -1)
STAGE_TABLE = "_embedding_stage"


def encode_vector(values: Sequence[float]) -> bytes:
    array = np.asarray(values, dtype=">f4")
    return struct.pack(">hh", array.shape[0], 0) + array.tobytes()


def encode_rows(items: Iterable[Tuple[int, Sequence[float]]]) -> bytes:
    """(chunk id, vector) pairs as a PostgreSQL binary COPY stream."""
    parts = [COPY_HEADER]
    for chunk_id, vector in items:
        payload = encode_vector(vector)
        parts.append(struct.pack(">hiqi", 2, 8, int(chunk_id), len(payload)))  # 2 fields: bigint id, vector
        parts.append(payload)
    parts.append(COPY_TRAILER)
    return b"".join(parts)


def write_embeddings(conn, items: list, dim: int) -> int:
    """Set the embedding of every listed chunk that has none yet; returns rows updated.

    Atomic inside the caller's transaction and safe to repeat: chunks that already hold a vector are left alone,
    so a retried batch never rewrites (or duplicates) vectors.
    """
    if not items:
        return 0
    conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS {STAGE_TABLE} (id BIGINT, embedding vector({int(dim)})) "
                 "ON COMMIT DROP")
    conn.execute(f"TRUNCATE {STAGE_TABLE}")
    with conn.cursor() as cursor:
        with cursor.copy(f"COPY {STAGE_TABLE} (id, embedding) FROM STDIN (FORMAT BINARY)") as copy:
            copy.write(encode_rows(items))
    return conn.execute(
        f"UPDATE document_chunks c SET embedding = s.embedding FROM {STAGE_TABLE} s "
        "WHERE c.id = s.id AND c.embedding IS NULL").rowcount
