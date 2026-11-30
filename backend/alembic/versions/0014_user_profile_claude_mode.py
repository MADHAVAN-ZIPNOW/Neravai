"""Per-user details and Claude settings for the Admin area.

app_users gets:
- email          the person's Gmail/work address; it can also be used to sign in (case-insensitive, unique when set);
- claude_mode    'shared' (the app-wide Claude the admin selected), 'own' (the user's own saved token) or 'off' (Claude is switched off for them);
- claude_token_id  which saved token 'own' uses (cleared if that token is deleted).

Existing rows keep working: they become 'shared'. Downgrade drops the three columns.
"""
from alembic import op

revision = "0014_user_claude_mode"
down_revision = "0013_admin_access"


def upgrade() -> None:
    op.execute("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS email TEXT")
    op.execute("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS claude_mode TEXT NOT NULL DEFAULT 'shared' CHECK (claude_mode IN ('shared', 'own', 'off'))")
    op.execute("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS claude_token_id BIGINT REFERENCES claude_tokens(id) ON DELETE SET NULL")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS app_users_email_unique ON app_users (lower(email)) WHERE email IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS app_users_email_unique")
    op.execute("ALTER TABLE app_users DROP COLUMN IF EXISTS claude_token_id")
    op.execute("ALTER TABLE app_users DROP COLUMN IF EXISTS claude_mode")
    op.execute("ALTER TABLE app_users DROP COLUMN IF EXISTS email")
