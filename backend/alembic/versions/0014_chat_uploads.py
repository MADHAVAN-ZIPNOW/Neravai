"""chat_uploads (PBI 1939): superseded, now a no-op.

The first version of "attach a document in a chat" stored its files in two tables (chat_uploads, chat_upload_questions) with integer foreign
keys to chat_sessions and documents. The final version reads the file as text and keeps it in memory only (app/services/chat_uploads.py), so
the tables are never used, and after the UUID primary keys (0015) an integer foreign key to chat_sessions can no longer be created.
The revision stays in the chain so a database that already applied it keeps a known revision; it creates nothing.
"""
from alembic import op

revision = "0014_chat_uploads"
down_revision = "0013_usage_events"


def upgrade() -> None:
    pass


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chat_upload_questions")
    op.execute("DROP TABLE IF EXISTS chat_uploads")
