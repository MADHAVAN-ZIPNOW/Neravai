"""usage events: one small row each time a signed-in user asks a question, generates a petition, uses a document or the
voice assistant. Counts and timing only. The label is a fixed phrase, never the question or any client detail."""
from alembic import op

revision = "0013_usage_events"
down_revision = "0012_bm25_repair"

EVENT_TYPES = "'question_asked', 'petition_generated', 'document_used', 'voice_session'"
FEATURES = "'qa', 'petition', 'search', 'voice'"


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE usage_events (
            id BIGSERIAL PRIMARY KEY,
            username TEXT NOT NULL,
            event_type TEXT NOT NULL,
            feature TEXT NOT NULL,
            duration_seconds INTEGER,
            label TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_usage_events_type CHECK (event_type IN ({EVENT_TYPES})),
            CONSTRAINT ck_usage_events_feature CHECK (feature IN ({FEATURES})),
            CONSTRAINT ck_usage_events_duration CHECK (duration_seconds IS NULL OR duration_seconds >= 0)
        )""")
    op.execute("CREATE INDEX ix_usage_events_user_time ON usage_events (username, created_at DESC)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_usage_events_user_time")
    op.execute("DROP TABLE IF EXISTS usage_events")
