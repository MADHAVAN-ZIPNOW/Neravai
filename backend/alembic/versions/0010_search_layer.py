"""search layer: full-text side table (sparse search), ColBERT token vectors, multi-vector table.

Additive and lock-safe, so the previous code keeps working and ingestion never stalls:
- `document_chunks` is NOT altered (no new column, no rewrite, no new index). The full-text vector lives in the side table
  `document_chunk_search`, filled by a trigger for new chunks and by a backfill for existing ones.
- Order matters. Anything that takes a lock on `document_chunks` (a foreign key to it, a trigger on it) keeps that lock until the
  migration commits, and blocks ingestion writes meanwhile. So the slow work (backfill, GIN index) runs first with no such lock,
  and the lock-taking statements come last, together, in a window of well under a second. `lock_timeout` makes the migration
  fail fast rather than queue behind a long transaction (a queued lock request would block every writer behind it).
- Never rewrite `document_chunks` in a later migration either (tests/test_migration_safety.py enforces it).
The ColBERT vector size comes from COLBERT_DIM at migration time (default 128) and is checked again when searching.
"""
import os

from alembic import op

revision = "0010"
down_revision = "0009"

COLBERT_DIM = int(os.environ.get("COLBERT_DIM", "128"))
CHUNK_DIM = 768  # document_chunks.embedding (multilingual-e5-base)

SYNC_FUNCTION = """
    CREATE FUNCTION document_chunk_search_sync() RETURNS trigger AS $$
    BEGIN
        INSERT INTO document_chunk_search (chunk_id, content_tsv)
        VALUES (NEW.id, to_tsvector('simple', NEW.content))
        ON CONFLICT (chunk_id) DO UPDATE SET content_tsv = EXCLUDED.content_tsv;
        RETURN NULL;
    END;
    $$ LANGUAGE plpgsql"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")

    # 1. Slow work first, no lock on document_chunks (reads only). 'simple' keeps Tamil words, case numbers (1234/2024) and
    #    abbreviations (w.p) whole, with no stemming or stop words, which is what exact legal terms need.
    op.execute("CREATE TABLE document_chunk_search (chunk_id BIGINT PRIMARY KEY, content_tsv tsvector NOT NULL)")
    op.execute("INSERT INTO document_chunk_search (chunk_id, content_tsv) "
               "SELECT id, to_tsvector('simple', content) FROM document_chunks")
    op.execute("CREATE INDEX ix_chunk_search_tsv ON document_chunk_search USING gin (content_tsv)")

    # 2. Lock-taking work last. From here on document_chunks is locked against writes until commit (a fraction of a second).
    #    Take the lock explicitly first: chunks deleted since the backfill read the table (a re-run replaces chunks) would
    #    leave orphan rows that make the foreign key fail, so they are removed while no writer can interfere.
    op.execute("LOCK TABLE document_chunks IN SHARE ROW EXCLUSIVE MODE")
    op.execute("DELETE FROM document_chunk_search s WHERE NOT EXISTS (SELECT 1 FROM document_chunks c WHERE c.id = s.chunk_id)")
    op.execute("ALTER TABLE document_chunk_search ADD CONSTRAINT fk_chunk_search_chunk "
               "FOREIGN KEY (chunk_id) REFERENCES document_chunks(id) ON DELETE CASCADE")

    # ColBERT: one row per token vector. Rows disappear with their chunk (reprocess, rollback, delete).
    op.execute("""
        CREATE TABLE document_chunk_colbert_status (
            chunk_id BIGINT PRIMARY KEY REFERENCES document_chunks(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            token_count INT NOT NULL,
            content_hash CHAR(64) NOT NULL,
            indexed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute(f"""
        CREATE TABLE document_chunk_token_embeddings (
            chunk_id BIGINT NOT NULL REFERENCES document_chunks(id) ON DELETE CASCADE,
            token_index INT NOT NULL,
            embedding halfvec({COLBERT_DIM}) NOT NULL,
            PRIMARY KEY (chunk_id, token_index)
        )""")
    op.execute("CREATE INDEX ix_token_embeddings_hnsw ON document_chunk_token_embeddings "
               "USING hnsw (embedding halfvec_cosine_ops)")

    # Multi-vector: several vectors per chunk (chunk, section, page, table). Every row is anchored to one chunk, so the same
    # metadata filters apply; section and page vectors are resolved to their best chunk when searching.
    op.execute(f"""
        CREATE TABLE document_chunk_vectors (
            id BIGSERIAL PRIMARY KEY,
            chunk_id BIGINT NOT NULL REFERENCES document_chunks(id) ON DELETE CASCADE,
            document_version_id BIGINT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
            vector_kind TEXT NOT NULL CHECK (vector_kind IN ('chunk', 'section', 'page', 'table')),
            section_title TEXT,
            page_number INT,
            embedding vector({CHUNK_DIM}) NOT NULL,
            model_version TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE UNIQUE INDEX uq_chunk_vectors_chunk_table ON document_chunk_vectors (chunk_id, vector_kind) "
               "WHERE vector_kind IN ('chunk', 'table')")
    op.execute("CREATE UNIQUE INDEX uq_chunk_vectors_section ON document_chunk_vectors "
               "(document_version_id, (coalesce(section_title, ''))) WHERE vector_kind = 'section'")
    op.execute("CREATE UNIQUE INDEX uq_chunk_vectors_page ON document_chunk_vectors (document_version_id, page_number) "
               "WHERE vector_kind = 'page'")
    op.execute("CREATE INDEX ix_chunk_vectors_version_kind ON document_chunk_vectors (document_version_id, vector_kind)")
    op.execute("CREATE INDEX ix_chunk_vectors_hnsw ON document_chunk_vectors USING hnsw (embedding vector_cosine_ops)")

    # 3. The trigger goes in last. While this transaction holds its lock no chunk can be inserted, so the catch-up below
    #    sees every chunk added since the backfill read the table; from commit on, the trigger covers every new chunk.
    op.execute(SYNC_FUNCTION)
    op.execute("CREATE TRIGGER trg_chunk_search_insert AFTER INSERT ON document_chunks "
               "FOR EACH ROW EXECUTE FUNCTION document_chunk_search_sync()")
    op.execute("CREATE TRIGGER trg_chunk_search_update AFTER UPDATE OF content ON document_chunks "
               "FOR EACH ROW WHEN (OLD.content IS DISTINCT FROM NEW.content) EXECUTE FUNCTION document_chunk_search_sync()")
    op.execute("INSERT INTO document_chunk_search (chunk_id, content_tsv) "
               "SELECT c.id, to_tsvector('simple', c.content) FROM document_chunks c "
               "WHERE NOT EXISTS (SELECT 1 FROM document_chunk_search s WHERE s.chunk_id = c.id)")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_chunk_search_update ON document_chunks")
    op.execute("DROP TRIGGER IF EXISTS trg_chunk_search_insert ON document_chunks")
    op.execute("DROP FUNCTION IF EXISTS document_chunk_search_sync()")
    op.execute("DROP TABLE IF EXISTS document_chunk_vectors")
    op.execute("DROP TABLE IF EXISTS document_chunk_token_embeddings")
    op.execute("DROP TABLE IF EXISTS document_chunk_colbert_status")
    op.execute("DROP TABLE IF EXISTS document_chunk_search")
