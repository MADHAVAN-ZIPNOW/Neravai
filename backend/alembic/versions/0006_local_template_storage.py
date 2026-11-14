"""local template storage: templates.file_url becomes templates.file_path (relative path only)"""
from alembic import op

revision = "0006"
down_revision = "0005"

RELATIVE_PATH_RULE = ("file_path IS NULL OR (file_path !~ '^(/|[A-Za-z]:)' AND strpos(file_path, '..') = 0 "
                      "AND strpos(file_path, chr(92)) = 0 AND strpos(file_path, '://') = 0)")


def upgrade() -> None:
    op.execute("ALTER TABLE templates RENAME COLUMN file_url TO file_path")
    # Any old value is a web address (S3 is no longer used). The file is not on local disk, so the column is
    # cleared and the DOCX must be uploaded again.
    op.execute("UPDATE templates SET file_path = NULL WHERE file_path ~ '^[A-Za-z][A-Za-z0-9+.-]*://'")
    op.execute(f"ALTER TABLE templates ADD CONSTRAINT ck_templates_file_path_relative CHECK ({RELATIVE_PATH_RULE})")
    op.execute("CREATE INDEX ix_templates_selection ON templates (petition_type, language, status)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_templates_selection")
    op.execute("ALTER TABLE templates DROP CONSTRAINT IF EXISTS ck_templates_file_path_relative")
    op.execute("ALTER TABLE templates RENAME COLUMN file_path TO file_url")
