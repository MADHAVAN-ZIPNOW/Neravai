"""template builder batches: many petitions uploaded together (or in one ZIP), a text hash for duplicate detection, and
sentence fingerprints (hashes only, never text) so petitions of the same kind can be compared with each other"""
from alembic import op

revision = "0009"
down_revision = "0008"

REFINE_STATUSES = "'waiting', 'running', 'done', 'not_needed'"
UNPACK_STATUSES = "'none', 'queued', 'running', 'done', 'failed'"
ZIP_PATH_RULE = ("zip_path IS NULL OR (zip_path !~ '^(/|[A-Za-z]:)' AND strpos(zip_path, '..') = 0 "
                 "AND strpos(zip_path, chr(92)) = 0 AND strpos(zip_path, '://') = 0)")


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE template_build_batches (
            id BIGSERIAL PRIMARY KEY,
            created_by TEXT NOT NULL,
            closed BOOLEAN NOT NULL DEFAULT FALSE,
            refine_status TEXT NOT NULL DEFAULT 'waiting',
            refine_report JSONB NOT NULL DEFAULT '[]'::jsonb,
            zip_path TEXT,
            unpack_status TEXT NOT NULL DEFAULT 'none',
            unpack_error TEXT,
            unpack_report JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            refined_at TIMESTAMPTZ,
            CONSTRAINT ck_build_batches_refine_status CHECK (refine_status IN ({REFINE_STATUSES})),
            CONSTRAINT ck_build_batches_unpack_status CHECK (unpack_status IN ({UNPACK_STATUSES})),
            CONSTRAINT ck_build_batches_zip_path_relative CHECK ({ZIP_PATH_RULE})
        )""")
    op.execute("""
        ALTER TABLE template_builds
            ADD COLUMN batch_id BIGINT REFERENCES template_build_batches (id) ON DELETE SET NULL,
            ADD COLUMN source_text_sha256 TEXT,
            ADD COLUMN fingerprints JSONB""")
    op.execute("CREATE INDEX ix_template_builds_batch_id ON template_builds (batch_id)")
    op.execute("CREATE INDEX ix_template_builds_source_text_sha256 ON template_builds (source_text_sha256)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_template_builds_source_text_sha256")
    op.execute("DROP INDEX IF EXISTS ix_template_builds_batch_id")
    op.execute("""
        ALTER TABLE template_builds
            DROP COLUMN IF EXISTS fingerprints, DROP COLUMN IF EXISTS source_text_sha256, DROP COLUMN IF EXISTS batch_id""")
    op.execute("DROP TABLE IF EXISTS template_build_batches")
