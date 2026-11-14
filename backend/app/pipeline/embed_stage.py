import hashlib
import time
from typing import List, Optional

import numpy as np

from app.core.config import settings
from app.core.redis_client import get_redis
from app.db.chunks_repo import fetch_unembedded, set_embeddings
from app.db.connection import db
from app.pipeline.chunk_stage import chunk_tag
from app.pipeline.context import JobContext
from app.pipeline.errors import PermanentError, RetryableError

MAX_ATTEMPTS = 3
_model: Optional[object] = None


def get_model():
    global _model
    if _model is None:
        import os

        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(int(os.environ.get("TORCH_THREADS", "4")))
        _model = SentenceTransformer(settings.embedding_model, device="cpu")
    return _model


def embedding_text(row: dict) -> str:
    title = f"{row['section_title']}\n" if row.get("section_title") else ""
    return f"passage: {title}{row['content']}"


def cache_key(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"emb:{settings.embedding_model_version}:{digest}"


def encode_with_backoff(texts: List[str]) -> np.ndarray:
    for attempt in range(MAX_ATTEMPTS):
        try:
            return get_model().encode(texts, batch_size=settings.embed_model_batch, normalize_embeddings=True,
                                      convert_to_numpy=True)
        except Exception as error:
            if attempt == MAX_ATTEMPTS - 1:
                raise RetryableError(f"embedding failed: {error}")
            time.sleep(2 ** attempt * 2)


def embed_rows(rows: list) -> list:
    cache = get_redis()
    texts = [embedding_text(r) for r in rows]
    keys = [cache_key(t) for t in texts]
    cached = cache.mget(keys)
    vectors: List[Optional[np.ndarray]] = [
        np.frombuffer(blob, dtype=np.float32) if blob else None for blob in cached
    ]
    missing = [i for i, v in enumerate(vectors) if v is None]
    if missing:
        fresh = encode_with_backoff([texts[i] for i in missing])
        pipe = cache.pipeline()  # one round trip to Redis for the whole batch
        for slot, vector in zip(missing, fresh):
            vectors[slot] = vector.astype(np.float32)
            pipe.set(keys[slot], vectors[slot].tobytes())
        pipe.execute()
    return [(row["id"], vector) for row, vector in zip(rows, vectors)]


def embed(ctx: JobContext) -> None:
    tag, total = chunk_tag(ctx), 0
    while True:
        with db() as conn:
            rows = fetch_unembedded(conn, ctx.version_id, tag, settings.embed_write_batch)
        if not rows:
            break
        items = embed_rows(rows)  # vectors are cached in Redis, so a crash before the write below costs little
        if any(len(vector) != settings.embedding_dim for _id, vector in items):
            raise PermanentError("embedding dimension does not match the database column", "failed")
        with db() as conn:
            set_embeddings(conn, items)  # one atomic bulk write; chunks that already have a vector are skipped
        total += len(items)
        ctx.info("EMBEDDING", f"{total} chunks embedded")
    ctx.info("EMBEDDING", f"{total} chunk embeddings stored (model {settings.embedding_model_version})")
