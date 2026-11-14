"""cases, chat sessions, chat messages and generated documents for the local drafting assistant"""
from alembic import op

revision = "0007"
down_revision = "0006"

CASE_STATUSES = "'collecting', 'template_choice_needed', 'no_template', 'ready', 'generated'"
RELATIVE_PATH_RULE = ("file_path IS NULL OR (file_path !~ '^(/|[A-Za-z]:)' AND strpos(file_path, '..') = 0 "
                      "AND strpos(file_path, chr(92)) = 0 AND strpos(file_path, '://') = 0)")


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE cases (
            id BIGSERIAL PRIMARY KEY,
            user_id TEXT NOT NULL,
            template_id BIGINT REFERENCES templates (id) ON DELETE RESTRICT,
            template_version TEXT,
            petition_type TEXT,
            jurisdiction TEXT,
            language TEXT,
            status TEXT NOT NULL DEFAULT 'collecting',
            case_data JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_cases_status CHECK (status IN ({CASE_STATUSES}))
        )""")
    op.execute("""
        CREATE TABLE chat_sessions (
            id BIGSERIAL PRIMARY KEY,
            user_id TEXT NOT NULL,
            case_id BIGINT NOT NULL REFERENCES cases (id) ON DELETE RESTRICT,
            title TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE chat_messages (
            id BIGSERIAL PRIMARY KEY,
            chat_session_id BIGINT NOT NULL REFERENCES chat_sessions (id) ON DELETE RESTRICT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_chat_messages_role CHECK (role IN ('user', 'assistant', 'system'))
        )""")
    op.execute(f"""
        CREATE TABLE generated_documents (
            id BIGSERIAL PRIMARY KEY,
            case_id BIGINT NOT NULL REFERENCES cases (id) ON DELETE RESTRICT,
            template_id BIGINT NOT NULL REFERENCES templates (id) ON DELETE RESTRICT,
            template_version TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            file_path TEXT,
            created_by TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_generated_documents_status CHECK (status IN ('draft', 'reviewed', 'approved')),
            CONSTRAINT ck_generated_documents_path_relative CHECK ({RELATIVE_PATH_RULE})
        )""")
    for name, table, columns in (("ix_cases_user_id", "cases", "user_id"), ("ix_cases_template_id", "cases", "template_id"),
                                 ("ix_chat_sessions_user_id", "chat_sessions", "user_id"),
                                 ("ix_chat_sessions_case_id", "chat_sessions", "case_id"),
                                 ("ix_chat_messages_session_id", "chat_messages", "chat_session_id, id"),
                                 ("ix_generated_documents_case_id", "generated_documents", "case_id")):
        op.execute(f"CREATE INDEX {name} ON {table} ({columns})")
    for table in ("cases", "chat_sessions"):  # templates_set_updated_at() comes from migration 0005
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION templates_set_updated_at()")


def downgrade() -> None:
    for table in ("generated_documents", "chat_messages", "chat_sessions", "cases"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
