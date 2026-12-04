"""UUID primary keys for the petition tables (templates, template builds, cases, chats, generated documents).

Every table that had `id BIGSERIAL PRIMARY KEY` gets `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`, and every column
that pointed at one of those ids becomes a UUID too. Why: a counter reveals how many rows exist and lets anyone guess the
next id in a URL; two databases (dev and production) can no longer give the same id to different rows; and rows can be made
by any server without asking the database for the next number.

What the upgrade does (inside one transaction, so a failure changes nothing):
1. adds a new UUID column next to each id and each foreign-key column and fills it from the old values. The application
   makes UUID version 7 ids (the time first), so old rows get version-7-shaped ids built from their created_at and old id:
   they keep their order and every relation (a section still belongs to the same template, a message to the same chat);
2. drops the old columns (with the primary keys, foreign keys, unique constraints and indexes that used them);
3. renames the new columns, makes them primary keys and puts every constraint and index back under the same names.
The "updated_at" triggers and the audit-log "cannot be changed" trigger are switched off during the copy and on again after,
so no row's updated_at moves and the audit log is not touched.

Files already on disk keep their paths: a stored path such as generated/5/9.docx is a path, not an id, and still works.

Downgrade turns the UUIDs back into numbers (1, 2, 3... in creation order). The numbers are new, but every relation is kept.
Take a backup first (pg_dump): the old numbers cannot be recovered after the upgrade.
"""
from alembic import op

revision = "0015_uuid_primary_keys"
down_revision = "0014_user_claude_mode"

TABLES = ("templates", "template_sections", "template_fields", "template_conditions", "ai_section_rules",
          "template_audit_logs", "template_build_batches", "template_builds", "template_build_events", "cases",
          "chat_sessions", "chat_messages", "generated_documents")

# (table, column, referenced table, NOT NULL?, ON DELETE)
FOREIGN_KEYS = (
    ("template_sections", "template_id", "templates", True, "RESTRICT"),
    ("template_fields", "template_id", "templates", True, "RESTRICT"),
    ("template_conditions", "template_id", "templates", True, "RESTRICT"),
    ("ai_section_rules", "template_id", "templates", True, "RESTRICT"),
    ("template_audit_logs", "template_id", "templates", True, "RESTRICT"),
    ("templates", "build_id", "template_builds", False, "SET NULL"),
    ("template_builds", "template_id", "templates", False, "RESTRICT"),
    ("template_builds", "batch_id", "template_build_batches", False, "SET NULL"),
    ("template_build_events", "build_id", "template_builds", True, "CASCADE"),
    ("cases", "template_id", "templates", False, "RESTRICT"),
    ("chat_sessions", "case_id", "cases", True, "RESTRICT"),
    ("chat_messages", "chat_session_id", "chat_sessions", True, "RESTRICT"),
    ("generated_documents", "case_id", "cases", True, "RESTRICT"),
    ("generated_documents", "template_id", "templates", True, "RESTRICT"),
)

SECTION_REF = ("FOREIGN KEY (template_id, {col}) REFERENCES template_sections (template_id, section_id) "
               "ON DELETE RESTRICT")


def _version7_from_row() -> str:
    """A version-7-shaped UUID: created_at in milliseconds (48 bits), version 7, variant 8, the old id in the last 12 hex digits."""
    return ("(lpad(to_hex((extract(epoch FROM created_at) * 1000)::bigint), 12, '0') || '7000' || '8000' || "
            "lpad(to_hex(id), 12, '0'))::uuid")


def _switch_triggers(state: str) -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} {state} TRIGGER USER")


def _restore_constraints() -> None:
    """Unique constraints, composite foreign keys and indexes that used the dropped columns, under their old names."""
    op.execute("ALTER TABLE template_sections ADD CONSTRAINT uq_sections_template_section UNIQUE (template_id, section_id)")
    op.execute("ALTER TABLE template_sections ADD CONSTRAINT uq_sections_template_order UNIQUE (template_id, section_order)")
    op.execute("ALTER TABLE template_fields ADD CONSTRAINT uq_fields_template_key UNIQUE (template_id, field_key)")
    op.execute("ALTER TABLE ai_section_rules ADD CONSTRAINT uq_ai_rules_template_section UNIQUE (template_id, section_id)")
    op.execute("ALTER TABLE template_conditions ADD CONSTRAINT fk_conditions_include_section "
               + SECTION_REF.format(col="include_section_id"))
    op.execute("ALTER TABLE template_conditions ADD CONSTRAINT fk_conditions_exclude_section "
               + SECTION_REF.format(col="exclude_section_id"))
    op.execute("ALTER TABLE ai_section_rules ADD CONSTRAINT fk_ai_rules_section " + SECTION_REF.format(col="section_id"))
    op.execute("""
        CREATE UNIQUE INDEX uq_conditions_rule ON template_conditions
            (template_id, condition_key, condition_value, include_section_id, (COALESCE(exclude_section_id, '')))""")
    for table in ("template_sections", "template_fields", "template_conditions", "ai_section_rules", "template_audit_logs"):
        op.execute(f"CREATE INDEX ix_{table}_template_id ON {table} (template_id)")
    for name, table, columns in (("ix_cases_template_id", "cases", "template_id"),
                                 ("ix_chat_sessions_case_id", "chat_sessions", "case_id"),
                                 ("ix_chat_messages_session_id", "chat_messages", "chat_session_id, id"),
                                 ("ix_generated_documents_case_id", "generated_documents", "case_id"),
                                 ("ix_template_builds_batch_id", "template_builds", "batch_id"),
                                 ("ix_template_build_events_build_id", "template_build_events", "build_id")):
        op.execute(f"CREATE INDEX {name} ON {table} ({columns})")


def _add_new_columns(new_type: str) -> None:
    _switch_triggers("DISABLE")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN id_new {new_type}")
    for table, column, _parent, _required, _action in FOREIGN_KEYS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN {column}_new {new_type}")


def _swap_columns() -> None:
    """Copies every relation to the new columns, drops the old ones, renames, and puts the constraints back."""
    for table, column, parent, _required, _action in FOREIGN_KEYS:
        op.execute(f"UPDATE {table} AS child SET {column}_new = p.id_new FROM {parent} AS p WHERE child.{column} = p.id")
    for table in TABLES:  # CASCADE drops the old primary key and the foreign keys that pointed at it
        op.execute(f"ALTER TABLE {table} DROP COLUMN id CASCADE")
        op.execute(f"ALTER TABLE {table} RENAME COLUMN id_new TO id")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET NOT NULL")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {table}_pkey PRIMARY KEY (id)")
    for table, column, parent, required, action in FOREIGN_KEYS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column} CASCADE")
        op.execute(f"ALTER TABLE {table} RENAME COLUMN {column}_new TO {column}")
        if required:
            op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET NOT NULL")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT fk_{table}_{column} FOREIGN KEY ({column}) "
                   f"REFERENCES {parent} (id) ON DELETE {action}")
    _restore_constraints()
    _switch_triggers("ENABLE")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")  # gen_random_uuid() is built in from PostgreSQL 13; this covers 12
    _add_new_columns("UUID")
    for table in TABLES:
        op.execute(f"UPDATE {table} SET id_new = {_version7_from_row()}")
    _swap_columns()
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET DEFAULT gen_random_uuid()")
        op.execute(f"DROP SEQUENCE IF EXISTS {table}_id_seq")


def downgrade() -> None:
    _add_new_columns("BIGINT")
    for table in TABLES:  # numbers in creation order (version-7 ids sort by creation time)
        op.execute(f"UPDATE {table} AS t SET id_new = n.rn FROM "
                   f"(SELECT id, row_number() OVER (ORDER BY id) AS rn FROM {table}) AS n WHERE t.id = n.id")
    _swap_columns()
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id DROP DEFAULT")
        op.execute(f"CREATE SEQUENCE {table}_id_seq OWNED BY {table}.id")
        op.execute(f"SELECT setval('{table}_id_seq', COALESCE((SELECT max(id) FROM {table}), 0) + 1, false)")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET DEFAULT nextval('{table}_id_seq')")
