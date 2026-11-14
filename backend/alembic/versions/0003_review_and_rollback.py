"""manual review fields and rollback status"""
from alembic import op

revision = "0003"
down_revision = "0002"

OCR_STATUSES = "'ACCEPTED', 'REVIEW', 'NEEDS_REVIEW', 'OCR_FAILED', 'APPROVED', 'REJECTED'"


def upgrade() -> None:
    op.execute("ALTER TABLE document_pages DROP CONSTRAINT IF EXISTS document_pages_ocr_status_check")
    op.execute(f"ALTER TABLE document_pages ADD CONSTRAINT document_pages_ocr_status_check CHECK (ocr_status IN ({OCR_STATUSES}))")
    op.execute("ALTER TABLE document_pages ADD COLUMN review_reason TEXT")
    op.execute("ALTER TABLE document_pages ADD COLUMN table_status TEXT CHECK (table_status IN ('OK', 'TABLE_NEEDS_REVIEW'))")
    op.execute("ALTER TABLE document_pages ADD COLUMN ocr_dpi INT")
    op.execute("ALTER TABLE document_pages ADD COLUMN needs_ocr BOOLEAN NOT NULL DEFAULT false")
    op.execute("""
        ALTER TABLE ingestion_jobs ADD COLUMN rollback_status TEXT NOT NULL DEFAULT 'NOT_NEEDED'
        CHECK (rollback_status IN ('NOT_NEEDED', 'ROLLED_BACK', 'ROLLBACK_FAILED'))""")
    op.execute("CREATE INDEX ix_pages_review ON document_pages (ocr_status) WHERE ocr_status IN ('NEEDS_REVIEW', 'REVIEW')")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_pages_review")
    op.execute("ALTER TABLE ingestion_jobs DROP COLUMN rollback_status")
    for column in ("needs_ocr", "ocr_dpi", "table_status", "review_reason"):
        op.execute(f"ALTER TABLE document_pages DROP COLUMN {column}")
