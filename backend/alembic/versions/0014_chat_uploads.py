"""documents a user uploads inside a chat to ask questions about (PBI 1939).

chat_uploads: one row per accepted file. The ingestion pipeline does the real work; the row only remembers whose file it is, which chat it
belongs to and where it was put (rel_path), so the screen can show its progress and the answer can be limited to it.
chat_upload_questions: the link between a question asked about an upload and the answer's outcome. It never holds the question or the answer.
"""
from alembic import op

revision = "0014_chat_uploads"
down_revision = "0013_usage_events"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE chat_uploads (
            id BIGSERIAL PRIMARY KEY,
            chat_session_id BIGINT NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
            username TEXT NOT NULL,
            file_name TEXT NOT NULL,
            file_type TEXT NOT NULL,
            size_bytes BIGINT NOT NULL CHECK (size_bytes > 0),
            file_hash CHAR(64) NOT NULL,
            rel_path TEXT NOT NULL UNIQUE,
            document_id BIGINT REFERENCES documents (id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_chat_uploads_chat_hash UNIQUE (chat_session_id, file_hash)
        )""")
    op.execute("CREATE INDEX ix_chat_uploads_chat ON chat_uploads (chat_session_id, id)")
    op.execute("CREATE INDEX ix_chat_uploads_user ON chat_uploads (username)")
    op.execute("""
        CREATE TABLE chat_upload_questions (
            id BIGSERIAL PRIMARY KEY,
            upload_id BIGINT NOT NULL REFERENCES chat_uploads (id) ON DELETE CASCADE,
            chat_session_id BIGINT NOT NULL,
            username TEXT NOT NULL,
            trace_id TEXT,
            answer_status TEXT NOT NULL,
            cited BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ix_chat_upload_questions_upload ON chat_upload_questions (upload_id, created_at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chat_upload_questions")
    op.execute("DROP TABLE IF EXISTS chat_uploads")
