import os
from dataclasses import dataclass


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    rabbitmq_url: str
    data_root: str
    source_root: str
    ocr_languages: str
    ocr_max_workers: int
    embedding_model: str
    embedding_model_version: str
    embedding_dim: int
    embed_write_batch: int
    embed_model_batch: int
    index_exclude_folders: tuple
    max_retries: int
    max_file_bytes: int
    chunk_min_tokens: int
    chunk_target_min: int
    chunk_target_max: int
    chunk_max_tokens: int
    overlap_max_tokens: int



def load_settings() -> Settings:
    excluded = os.environ.get("INDEX_EXCLUDE_FOLDERS", "")
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://"),
        redis_url=os.environ.get("REDIS_URL", "redis://redis:6379/0"),
        rabbitmq_url=os.environ.get("RABBITMQ_URL", ""),
        data_root=os.environ.get("DATA_ROOT", "/data"),
        source_root=os.environ.get("SOURCE_ROOT", "/source"),
        ocr_languages=os.environ.get("OCR_LANGUAGES", "eng+tam"),
        ocr_max_workers=_env_int("OCR_MAX_WORKERS", 2),
        embedding_model=os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-base"),
        embedding_model_version=os.environ.get("EMBEDDING_MODEL_VERSION", "e5-base-v1"),
        embedding_dim=_env_int("EMBEDDING_DIM", 768),
        embed_write_batch=_env_int("EMBED_WRITE_BATCH", 256),  # chunks embedded, then stored in one transaction
        embed_model_batch=_env_int("EMBED_MODEL_BATCH", 16),  # chunks per model forward pass (memory vs speed)
        index_exclude_folders=tuple(f.strip().lower() for f in excluded.split(",") if f.strip()),
        max_retries=_env_int("MAX_RETRIES", 3),
        max_file_bytes=_env_int("MAX_FILE_MB", 500) * 1024 * 1024,
        # e5 models read at most 512 tokens, so chunks must stay below that.
        chunk_min_tokens=100,
        chunk_target_min=_env_int("CHUNK_TARGET_MIN", 400),
        chunk_target_max=_env_int("CHUNK_TARGET_MAX", 480),
        chunk_max_tokens=_env_int("CHUNK_MAX_TOKENS", 500),
        overlap_max_tokens=100,
    )


settings = load_settings()
