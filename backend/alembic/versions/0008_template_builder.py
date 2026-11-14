"""template builder: uploaded petitions become draft templates; templates gain variant labels and a fingerprint"""
from alembic import op

revision = "0008"
down_revision = "0007"

BUILD_STATUSES = "'queued', 'running', 'ready_for_review', 'failed', 'saved', 'discarded'"
EVENT_STATUSES = "'started', 'done', 'warning', 'failed', 'skipped'"
RELATIVE_PATH_RULE = ("source_path IS NULL OR (source_path !~ '^(/|[A-Za-z]:)' AND strpos(source_path, '..') = 0 "
                      "AND strpos(source_path, chr(92)) = 0 AND strpos(source_path, '://') = 0)")


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE template_builds (
            id BIGSERIAL PRIMARY KEY,
            created_by TEXT NOT NULL,
            source_name TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            source_bytes INTEGER NOT NULL,
            source_path TEXT,
            status TEXT NOT NULL DEFAULT 'queued',
            stage TEXT,
            progress INTEGER NOT NULL DEFAULT 0,
            error_code TEXT,
            error_message TEXT,
            draft_json JSONB,
            report JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            decisions JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            template_id BIGINT REFERENCES templates (id) ON DELETE RESTRICT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at TIMESTAMPTZ,
            CONSTRAINT ck_builds_status CHECK (status IN ({BUILD_STATUSES})),
            CONSTRAINT ck_builds_progress CHECK (progress BETWEEN 0 AND 100),
            CONSTRAINT ck_builds_source_path_relative CHECK ({RELATIVE_PATH_RULE})
        )""")
    op.execute("CREATE INDEX ix_template_builds_created_by ON template_builds (created_by)")
    op.execute("CREATE INDEX ix_template_builds_status ON template_builds (status)")
    op.execute("CREATE INDEX ix_template_builds_source_sha256 ON template_builds (source_sha256)")
    op.execute(f"""
        CREATE TABLE template_build_events (
            id BIGSERIAL PRIMARY KEY,
            build_id BIGINT NOT NULL REFERENCES template_builds (id) ON DELETE CASCADE,
            stage TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT,
            duration_ms INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_build_events_status CHECK (status IN ({EVENT_STATUSES}))
        )""")
    op.execute("CREATE INDEX ix_template_build_events_build_id ON template_build_events (build_id)")
    # Several templates may share a petition type: each is a "variant" (its template_name); a variant has versions.
    op.execute("""
        ALTER TABLE templates
            ADD COLUMN variant_label TEXT,
            ADD COLUMN variant_description TEXT,
            ADD COLUMN content_fingerprint TEXT,
            ADD COLUMN build_id BIGINT REFERENCES template_builds (id) ON DELETE SET NULL""")
    op.execute("CREATE INDEX ix_templates_content_fingerprint ON templates (content_fingerprint)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_templates_content_fingerprint")
    op.execute("""
        ALTER TABLE templates
            DROP COLUMN IF EXISTS build_id, DROP COLUMN IF EXISTS content_fingerprint,
            DROP COLUMN IF EXISTS variant_description, DROP COLUMN IF EXISTS variant_label""")
    op.execute("DROP TABLE IF EXISTS template_build_events")
    op.execute("DROP TABLE IF EXISTS template_builds")
