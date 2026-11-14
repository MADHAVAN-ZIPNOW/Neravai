"""initial ingestion schema

Embedding dimension 768 matches multilingual-e5-base. Changing the model to a
different dimension needs a new migration (new vector column + re-embed).
"""
from alembic import op

revision = "0001"
down_revision = None

JOB_STATUSES = (
    "DETECTED", "VALIDATING", "QUEUED", "EXTRACTING", "OCR_RUNNING", "OCR_REVIEW",
    "CLEANING", "LAYOUT_PROCESSING", "STRUCTURING", "CHUNKING", "EMBEDDING",
    "INDEXING", "ACCEPTANCE_TESTING", "COMPLETED", "COMPLETED_WITH_WARNINGS",
    "FAILED", "DEAD_LETTER", "SUPERSEDED", "ARCHIVED",
)
VERSION_STATUSES = ("ACTIVE", "PROCESSING", "SUPERSEDED", "ARCHIVED", "FAILED")


def quoted(values: tuple) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute("""
        CREATE TABLE users (
            id BIGSERIAL PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'admin',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")

    op.execute("""
        CREATE TABLE documents (
            id BIGSERIAL PRIMARY KEY,
            logical_key TEXT NOT NULL UNIQUE,
            matter_name TEXT,
            file_name TEXT NOT NULL,
            file_type TEXT NOT NULL,
            active_version_id BIGINT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")

    op.execute(f"""
        CREATE TABLE document_versions (
            id BIGSERIAL PRIMARY KEY,
            document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            version_number INT NOT NULL,
            file_name TEXT NOT NULL,
            source_path TEXT,
            storage_key TEXT,
            file_hash CHAR(64) NOT NULL UNIQUE,
            text_hash CHAR(64),
            alternate_of_version_id BIGINT REFERENCES document_versions(id),
            version_status TEXT NOT NULL DEFAULT 'PROCESSING'
                CHECK (version_status IN ({quoted(VERSION_STATUSES)})),
            superseded_by_document_version BIGINT REFERENCES document_versions(id),
            page_count INT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            indexed_at TIMESTAMPTZ,
            archived_at TIMESTAMPTZ,
            UNIQUE (document_id, version_number)
        )""")
    op.execute("""
        ALTER TABLE documents ADD CONSTRAINT fk_documents_active_version
        FOREIGN KEY (active_version_id) REFERENCES document_versions(id)""")
    op.execute("CREATE INDEX ix_versions_text_hash ON document_versions (text_hash)")

    op.execute("""
        CREATE TABLE document_pages (
            id BIGSERIAL PRIMARY KEY,
            document_version_id BIGINT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
            page_number INT NOT NULL,
            extraction_method TEXT NOT NULL CHECK (extraction_method IN ('native_text', 'ocr')),
            ocr_confidence REAL,
            ocr_status TEXT CHECK (ocr_status IN ('ACCEPTED', 'REVIEW', 'NEEDS_REVIEW', 'OCR_FAILED')),
            layout_type TEXT,
            text TEXT,
            UNIQUE (document_version_id, page_number)
        )""")

    op.execute("""
        CREATE TABLE document_blocks (
            id BIGSERIAL PRIMARY KEY,
            document_version_id BIGINT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
            page_number INT NOT NULL,
            block_index INT NOT NULL,
            block_type TEXT NOT NULL,
            layout_type TEXT,
            section_title TEXT,
            text TEXT NOT NULL,
            UNIQUE (document_version_id, block_index)
        )""")

    op.execute("""
        CREATE TABLE document_chunks (
            id BIGSERIAL PRIMARY KEY,
            document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            document_version_id BIGINT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
            chunk_index INT NOT NULL,
            start_page INT NOT NULL,
            end_page INT NOT NULL,
            section_title TEXT,
            paragraph_numbers TEXT[],
            content TEXT NOT NULL,
            token_count INT NOT NULL,
            content_hash CHAR(64) NOT NULL,
            embedding_model TEXT NOT NULL,
            embedding_model_version TEXT NOT NULL,
            embedding vector(768),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (document_version_id, chunk_index, embedding_model_version)
        )""")
    op.execute("CREATE INDEX ix_chunks_content_hash ON document_chunks (document_version_id, content_hash)")
    op.execute("""
        CREATE INDEX ix_chunks_embedding_hnsw ON document_chunks
        USING hnsw (embedding vector_cosine_ops)""")

    op.execute(f"""
        CREATE TABLE ingestion_jobs (
            id BIGSERIAL PRIMARY KEY,
            document_version_id BIGINT REFERENCES document_versions(id) ON DELETE CASCADE,
            source_path TEXT,
            status TEXT NOT NULL DEFAULT 'DETECTED'
                CHECK (status IN ({quoted(JOB_STATUSES)})),
            current_stage TEXT,
            retry_count INT NOT NULL DEFAULT 0,
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            completed_at TIMESTAMPTZ
        )""")
    op.execute("CREATE INDEX ix_jobs_status ON ingestion_jobs (status)")

    op.execute("""
        CREATE TABLE job_events (
            id BIGSERIAL PRIMARY KEY,
            job_id BIGINT NOT NULL REFERENCES ingestion_jobs(id) ON DELETE CASCADE,
            stage TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            duration_ms INT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ix_job_events_job ON job_events (job_id, id)")

    op.execute("""
        CREATE TABLE processing_errors (
            id BIGSERIAL PRIMARY KEY,
            job_id BIGINT REFERENCES ingestion_jobs(id) ON DELETE CASCADE,
            document_version_id BIGINT REFERENCES document_versions(id) ON DELETE CASCADE,
            stage TEXT NOT NULL,
            page_number INT,
            error_type TEXT NOT NULL,
            message TEXT NOT NULL,
            retry_count INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")

    op.execute("""
        CREATE TABLE ingestion_test_results (
            id BIGSERIAL PRIMARY KEY,
            job_id BIGINT REFERENCES ingestion_jobs(id) ON DELETE CASCADE,
            document_version_id BIGINT REFERENCES document_versions(id) ON DELETE CASCADE,
            test_name TEXT NOT NULL,
            passed BOOLEAN NOT NULL,
            details JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    for table in (
        "ingestion_test_results", "processing_errors", "job_events", "ingestion_jobs",
        "document_chunks", "document_blocks", "document_pages",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("ALTER TABLE documents DROP CONSTRAINT IF EXISTS fk_documents_active_version")
    for table in ("document_versions", "documents", "users"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
