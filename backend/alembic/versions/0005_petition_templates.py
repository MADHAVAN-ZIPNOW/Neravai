"""petition template storage: templates, sections, fields, conditions, AI rules, audit logs"""
from alembic import op

revision = "0005"
down_revision = "0004"

STATUSES = "'draft', 'ready_for_legal_review', 'approved'"
SECTION_TYPES = ("'fixed_legal_text', 'variable_text', 'conditional_section', 'optional_clause', "
                 "'ai_generated_section', 'formatting_only', 'remove'")
FIELD_TYPES = ("'text', 'date', 'number', 'boolean', 'enum', 'address', 'rich_text', 'ai_generated', 'json_array'")
STAMPED_TABLES = ("templates", "template_sections", "template_fields", "template_conditions", "ai_section_rules")
TS = "created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
OWNER = "template_id BIGINT NOT NULL REFERENCES templates (id) ON DELETE RESTRICT"
SECTION_REF = ("FOREIGN KEY (template_id, {col}) REFERENCES template_sections (template_id, section_id) "
               "ON DELETE RESTRICT")


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE templates (
            id BIGSERIAL PRIMARY KEY,
            template_name TEXT NOT NULL,
            petition_type TEXT NOT NULL,
            jurisdiction TEXT NOT NULL,
            language TEXT NOT NULL,
            version TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            file_url TEXT,
            source_document_id TEXT,
            template_summary TEXT,
            raw_template_json JSONB NOT NULL,
            created_by TEXT NOT NULL,
            approved_by TEXT,
            {TS},
            CONSTRAINT uq_templates_name_version UNIQUE (template_name, version),
            CONSTRAINT ck_templates_status CHECK (status IN ({STATUSES})),
            CONSTRAINT ck_templates_approved_by CHECK ((status = 'approved') = (approved_by IS NOT NULL))
        )""")
    op.execute(f"""
        CREATE TABLE template_sections (
            id BIGSERIAL PRIMARY KEY,
            {OWNER},
            section_id TEXT NOT NULL,
            section_name TEXT NOT NULL,
            section_order INTEGER NOT NULL,
            section_type TEXT NOT NULL,
            original_text TEXT NOT NULL DEFAULT '',
            cleaned_template_text TEXT NOT NULL DEFAULT '',
            placeholders JSONB NOT NULL DEFAULT '[]'::jsonb,
            is_required BOOLEAN NOT NULL,
            condition JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            notes TEXT,
            {TS},
            CONSTRAINT uq_sections_template_section UNIQUE (template_id, section_id),
            CONSTRAINT uq_sections_template_order UNIQUE (template_id, section_order),
            CONSTRAINT ck_sections_type CHECK (section_type IN ({SECTION_TYPES})),
            CONSTRAINT ck_sections_order_positive CHECK (section_order > 0),
            CONSTRAINT ck_sections_placeholders_array CHECK (jsonb_typeof(placeholders) = 'array')
        )""")
    op.execute(f"""
        CREATE TABLE template_fields (
            id BIGSERIAL PRIMARY KEY,
            {OWNER},
            field_key TEXT NOT NULL,
            field_label TEXT NOT NULL,
            field_type TEXT NOT NULL,
            is_required BOOLEAN NOT NULL,
            validation_rule TEXT,
            example_value TEXT,
            source TEXT,
            sensitive BOOLEAN NOT NULL DEFAULT false,
            depends_on JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            item_schema JSONB,
            {TS},
            CONSTRAINT uq_fields_template_key UNIQUE (template_id, field_key),
            CONSTRAINT ck_fields_type CHECK (field_type IN ({FIELD_TYPES})),
            CONSTRAINT ck_fields_array_schema CHECK (field_type <> 'json_array' OR item_schema IS NOT NULL)
        )""")
    op.execute(f"""
        CREATE TABLE template_conditions (
            id BIGSERIAL PRIMARY KEY,
            {OWNER},
            condition_key TEXT NOT NULL,
            condition_operator TEXT NOT NULL,
            condition_value JSONB NOT NULL,
            include_section_id TEXT NOT NULL,
            exclude_section_id TEXT,
            description TEXT,
            {TS},
            CONSTRAINT fk_conditions_include_section {SECTION_REF.format(col="include_section_id")},
            CONSTRAINT fk_conditions_exclude_section {SECTION_REF.format(col="exclude_section_id")},
            CONSTRAINT ck_conditions_not_same_section
                CHECK (exclude_section_id IS NULL OR include_section_id <> exclude_section_id)
        )""")
    op.execute("""
        CREATE UNIQUE INDEX uq_conditions_rule ON template_conditions
            (template_id, condition_key, condition_value, include_section_id, (COALESCE(exclude_section_id, '')))""")
    op.execute(f"""
        CREATE TABLE ai_section_rules (
            id BIGSERIAL PRIMARY KEY,
            {OWNER},
            section_id TEXT NOT NULL,
            section_name TEXT NOT NULL,
            placeholder TEXT NOT NULL,
            required_inputs JSONB NOT NULL,
            approved_clause_types TEXT[] NOT NULL DEFAULT '{{}}',
            drafting_instructions TEXT NOT NULL,
            must_not_include TEXT[] NOT NULL,
            validation_rules TEXT[] NOT NULL DEFAULT '{{}}',
            requires_lawyer_approval BOOLEAN NOT NULL DEFAULT true,
            {TS},
            CONSTRAINT fk_ai_rules_section {SECTION_REF.format(col="section_id")},
            CONSTRAINT uq_ai_rules_template_section UNIQUE (template_id, section_id),
            CONSTRAINT ck_ai_rules_inputs
                CHECK (jsonb_typeof(required_inputs) = 'array' AND jsonb_array_length(required_inputs) > 0),
            CONSTRAINT ck_ai_rules_must_not CHECK (cardinality(must_not_include) > 0)
        )""")
    op.execute("""
        CREATE TABLE template_audit_logs (
            id BIGSERIAL PRIMARY KEY,
            template_id BIGINT NOT NULL REFERENCES templates (id) ON DELETE RESTRICT,
            action TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            old_value JSONB,
            new_value JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_audit_action CHECK (action IN ('create', 'update'))
        )""")
    for table, column in (("templates", "template_name"), ("templates", "petition_type"), ("templates", "jurisdiction"),
                          ("templates", "language"), ("templates", "status")):
        op.execute(f"CREATE INDEX ix_{table}_{column} ON {table} ({column})")
    for table in ("template_sections", "template_fields", "template_conditions", "ai_section_rules",
                  "template_audit_logs"):
        op.execute(f"CREATE INDEX ix_{table}_template_id ON {table} (template_id)")
    op.execute("""
        CREATE FUNCTION templates_set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN NEW.updated_at = now(); RETURN NEW; END $$""")
    for table in STAMPED_TABLES:
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION templates_set_updated_at()")
    op.execute("""
        CREATE FUNCTION template_audit_logs_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'template_audit_logs rows cannot be changed or deleted'; END $$""")
    op.execute("CREATE TRIGGER trg_template_audit_logs_immutable BEFORE UPDATE OR DELETE ON template_audit_logs "
               "FOR EACH ROW EXECUTE FUNCTION template_audit_logs_immutable()")


def downgrade() -> None:
    for table in ("template_audit_logs", "ai_section_rules", "template_conditions", "template_fields",
                  "template_sections", "templates"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("DROP FUNCTION IF EXISTS template_audit_logs_immutable()")
    op.execute("DROP FUNCTION IF EXISTS templates_set_updated_at()")
