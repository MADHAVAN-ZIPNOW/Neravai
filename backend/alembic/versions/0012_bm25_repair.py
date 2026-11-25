"""BM25 repair: make sure the full-text side table `document_chunk_search` exists, complete and kept up to date. Safe to run on any database.

Why this exists: a database that has the chunk table but never ran migration 0010 (for example one that was migrated by another branch) has no
`document_chunk_search`, so BM25 search fails with UndefinedTable. 0010 creates it for databases that follow this branch's history; this migration repairs
the others, and is a no-op on a database where 0010 already did everything. It creates ONLY what is missing, and never touches or deletes a chunk:

  1. the table (chunk_id primary key, content_tsv tsvector)                           IF NOT EXISTS
  2. a row for every chunk that has none: to_tsvector('simple', content)             the SAME text-search configuration the query code uses
     ('simple': no stemming, Tamil words and case numbers stay whole; the query side is plainto_tsquery('simple', ...), so the two must match)
  3. the GIN index                                                                   IF NOT EXISTS
  4. the foreign key to document_chunks (ON DELETE CASCADE), only if absent          orphan rows (derived data, never chunks) are removed first
  5. the two sync triggers and their function, only if absent                       so a chunk added or edited later is searchable at once

Lock discipline (see tests/test_migration_safety.py): the slow work (2, 3) runs first and takes no lock on document_chunks; the lock-taking statements
(4, 5) come last, inside a short lock_timeout, so the migration fails fast instead of queueing behind a long transaction and stalling ingestion.
document_chunks itself is not altered, rewritten or indexed.

Downgrade is a deliberate no-op: these objects belong to migration 0010 (whose downgrade removes them); dropping them here could remove objects this
migration did not create."""
from alembic import op

revision = "0012_bm25_repair"
down_revision = "0011"

SYNC_FUNCTION = """
    CREATE OR REPLACE FUNCTION document_chunk_search_sync() RETURNS trigger AS $$
    BEGIN
        INSERT INTO document_chunk_search (chunk_id, content_tsv)
        VALUES (NEW.id, to_tsvector('simple', NEW.content))
        ON CONFLICT (chunk_id) DO UPDATE SET content_tsv = EXCLUDED.content_tsv;
        RETURN NULL;
    END;
    $$ LANGUAGE plpgsql"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")

    # 1-3. Slow work first; reads document_chunks only.
    op.execute("CREATE TABLE IF NOT EXISTS document_chunk_search (chunk_id BIGINT PRIMARY KEY, content_tsv tsvector NOT NULL)")
    op.execute("INSERT INTO document_chunk_search (chunk_id, content_tsv) "
               "SELECT c.id, to_tsvector('simple', c.content) FROM document_chunks c "
               "WHERE NOT EXISTS (SELECT 1 FROM document_chunk_search s WHERE s.chunk_id = c.id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_chunk_search_tsv ON document_chunk_search USING gin (content_tsv)")

    # 4. The foreign key, only if it is missing. Take the lock first so no chunk can disappear between the orphan cleanup and the constraint.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_chunk_search_chunk') THEN
                LOCK TABLE document_chunks IN SHARE ROW EXCLUSIVE MODE;
                DELETE FROM document_chunk_search s WHERE NOT EXISTS (SELECT 1 FROM document_chunks c WHERE c.id = s.chunk_id);
                ALTER TABLE document_chunk_search ADD CONSTRAINT fk_chunk_search_chunk
                    FOREIGN KEY (chunk_id) REFERENCES document_chunks(id) ON DELETE CASCADE;
            END IF;
        END $$""")

    # 5. The sync triggers, only if absent (an existing trigger is left exactly as it is). A final catch-up covers chunks added since step 2.
    op.execute(SYNC_FUNCTION)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_chunk_search_insert' AND tgrelid = 'document_chunks'::regclass) THEN
                CREATE TRIGGER trg_chunk_search_insert AFTER INSERT ON document_chunks
                    FOR EACH ROW EXECUTE FUNCTION document_chunk_search_sync();
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_chunk_search_update' AND tgrelid = 'document_chunks'::regclass) THEN
                CREATE TRIGGER trg_chunk_search_update AFTER UPDATE OF content ON document_chunks
                    FOR EACH ROW WHEN (OLD.content IS DISTINCT FROM NEW.content) EXECUTE FUNCTION document_chunk_search_sync();
            END IF;
        END $$""")
    op.execute("INSERT INTO document_chunk_search (chunk_id, content_tsv) "
               "SELECT c.id, to_tsvector('simple', c.content) FROM document_chunks c "
               "WHERE NOT EXISTS (SELECT 1 FROM document_chunk_search s WHERE s.chunk_id = c.id)")


def downgrade() -> None:
    """No-op on purpose: the objects belong to migration 0010; see the module note."""
