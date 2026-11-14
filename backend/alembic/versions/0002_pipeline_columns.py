"""pipeline working columns and audit log"""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("ALTER TABLE ingestion_jobs ADD COLUMN file_name TEXT")
    op.execute("ALTER TABLE ingestion_jobs ADD COLUMN meta JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE document_pages ADD COLUMN raw_blocks JSONB")
    op.execute("ALTER TABLE document_blocks ADD COLUMN section_kind TEXT")
    op.execute("ALTER TABLE document_blocks ADD COLUMN paragraph_number TEXT")
    op.execute("ALTER TABLE document_blocks ADD COLUMN group_index INT")
    op.execute("""
        CREATE TABLE audit_log (
            id BIGSERIAL PRIMARY KEY,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT,
            detail JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit_log")
    for stmt in (
        "ALTER TABLE document_blocks DROP COLUMN group_index",
        "ALTER TABLE document_blocks DROP COLUMN paragraph_number",
        "ALTER TABLE document_blocks DROP COLUMN section_kind",
        "ALTER TABLE document_pages DROP COLUMN raw_blocks",
        "ALTER TABLE ingestion_jobs DROP COLUMN meta",
        "ALTER TABLE ingestion_jobs DROP COLUMN file_name",
    ):
        op.execute(stmt)
