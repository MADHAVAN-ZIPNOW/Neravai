"""per-chunk metadata payload: file-level + chunk-level fields stored on every chunk row"""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("ALTER TABLE document_chunks ADD COLUMN metadata JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("""
        UPDATE document_chunks c SET metadata = jsonb_build_object(
            'document_id', d.id,
            'file_name', d.file_name,
            'file_type', d.file_type,
            'matter_name', d.matter_name,
            'folder_path', split_part(d.logical_key, '|', 1),
            'version_number', v.version_number,
            'file_hash', v.file_hash,
            'page_count', v.page_count,
            'ingested_at', v.created_at,
            'chunk_index', c.chunk_index,
            'start_page', c.start_page,
            'end_page', c.end_page,
            'section_title', c.section_title,
            'paragraph_numbers', to_jsonb(c.paragraph_numbers),
            'token_count', c.token_count,
            'content_hash', c.content_hash
        )
        FROM document_versions v JOIN documents d ON d.id = v.document_id
        WHERE v.id = c.document_version_id""")
    op.execute("CREATE INDEX ix_chunks_metadata ON document_chunks USING gin (metadata jsonb_path_ops)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_metadata")
    op.execute("ALTER TABLE document_chunks DROP COLUMN metadata")
