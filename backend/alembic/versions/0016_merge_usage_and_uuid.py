"""Join the two migration lines: usage events / chat uploads (0013-0014, from the desktop and upload branches) and the admin / UUID line (0013-0015)."""
revision = "0016_merge_usage_and_uuid"
down_revision = ("0015_uuid_primary_keys", "0014_chat_uploads")


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
