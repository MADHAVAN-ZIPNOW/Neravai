"""Admin access: logins created in the app, and Claude tokens the admin can switch between.

- app_users: sign-ins created by the admin (and an optional override of the admin's own password). The .env users keep working; a row here
  with the same name wins, which is how "change the admin password" works without editing .env.
- claude_tokens: one row per person's Claude login token, stored encrypted; at most one is active (the one the whole app uses).

Both are new tables: nothing existing is touched. Downgrade drops them.
"""
from alembic import op

revision = "0013_admin_access"
down_revision = "0012_bm25_repair"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS app_users (
            username      TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL CHECK (role IN ('admin', 'uploader', 'viewer')),
            disabled      BOOLEAN NOT NULL DEFAULT FALSE,
            created_by    TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE IF NOT EXISTS claude_tokens (
            id             BIGSERIAL PRIMARY KEY,
            label          TEXT NOT NULL,
            token_encrypted TEXT NOT NULL,
            hint           TEXT NOT NULL,
            active         BOOLEAN NOT NULL DEFAULT FALSE,
            added_by       TEXT,
            created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_test_at   TIMESTAMPTZ,
            last_test_ok   BOOLEAN,
            last_test_note TEXT
        )""")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS claude_tokens_one_active ON claude_tokens (active) WHERE active")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS claude_tokens")
    op.execute("DROP TABLE IF EXISTS app_users")
