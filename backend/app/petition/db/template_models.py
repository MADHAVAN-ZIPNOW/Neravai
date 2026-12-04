"""SQLAlchemy 2.0 models for stored petition templates. Tables match Alembic migrations 0005 and 0015 (UUID primary keys)."""
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index,
                        Integer, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.petition.db.ids import new_id

TEMPLATE_STATUSES = ("draft", "ready_for_legal_review", "approved")
SECTION_TYPES = ("fixed_legal_text", "variable_text", "conditional_section", "optional_clause",
                 "ai_generated_section", "formatting_only", "remove")
FIELD_TYPES = ("text", "date", "number", "boolean", "enum", "address", "rich_text", "ai_generated", "json_array")
AUDIT_ACTIONS = ("create", "update")
# A stored file path must be relative: no leading slash or drive letter, no '..', no backslash, no URL.
RELATIVE_PATH_RULE = ("file_path IS NULL OR (file_path !~ '^(/|[A-Za-z]:)' AND strpos(file_path, '..') = 0 "
                      "AND strpos(file_path, chr(92)) = 0 AND strpos(file_path, '://') = 0)")


def _in(column: str, values: tuple) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _pk() -> Any:
    """A UUID primary key: made by the application (version 7, time-ordered); the database makes one when a row is
    inserted by hand or by another program."""
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id, server_default=text("gen_random_uuid()"))


def _created() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _updated() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class TemplateBase(DeclarativeBase):
    pass


class Template(TemplateBase):
    __tablename__ = "templates"
    __table_args__ = (
        UniqueConstraint("template_name", "version", name="uq_templates_name_version"),
        CheckConstraint(_in("status", TEMPLATE_STATUSES), name="ck_templates_status"),
        CheckConstraint("(status = 'approved') = (approved_by IS NOT NULL)", name="ck_templates_approved_by"),
        CheckConstraint(RELATIVE_PATH_RULE, name="ck_templates_file_path_relative"),
        Index("ix_templates_template_name", "template_name"),
        Index("ix_templates_petition_type", "petition_type"),
        Index("ix_templates_jurisdiction", "jurisdiction"),
        Index("ix_templates_language", "language"),
        Index("ix_templates_status", "status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_name: Mapped[str] = mapped_column(Text, nullable=False)
    petition_type: Mapped[str] = mapped_column(Text, nullable=False)
    jurisdiction: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    file_path: Mapped[Optional[str]] = mapped_column(Text)
    source_document_id: Mapped[Optional[str]] = mapped_column(Text)
    template_summary: Mapped[Optional[str]] = mapped_column(Text)
    raw_template_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(Text)
    # A variant is one template_name; its versions share it. The label and description tell lawyers the variants apart.
    variant_label: Mapped[Optional[str]] = mapped_column(Text)
    variant_description: Mapped[Optional[str]] = mapped_column(Text)
    content_fingerprint: Mapped[Optional[str]] = mapped_column(Text)
    build_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("template_builds.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    sections = relationship("TemplateSection", viewonly=True, order_by="TemplateSection.section_order")
    fields = relationship("TemplateField", viewonly=True)
    conditions = relationship("TemplateCondition", viewonly=True)
    ai_rules = relationship("AiSectionRule", viewonly=True)


class TemplateSection(TemplateBase):
    __tablename__ = "template_sections"
    __table_args__ = (
        UniqueConstraint("template_id", "section_id", name="uq_sections_template_section"),
        UniqueConstraint("template_id", "section_order", name="uq_sections_template_order"),
        CheckConstraint(_in("section_type", SECTION_TYPES), name="ck_sections_type"),
        CheckConstraint("section_order > 0", name="ck_sections_order_positive"),
        CheckConstraint("jsonb_typeof(placeholders) = 'array'", name="ck_sections_placeholders_array"),
        Index("ix_template_sections_template_id", "template_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False)
    section_id: Mapped[str] = mapped_column(Text, nullable=False)
    section_name: Mapped[str] = mapped_column(Text, nullable=False)
    section_order: Mapped[int] = mapped_column(Integer, nullable=False)
    section_type: Mapped[str] = mapped_column(Text, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    cleaned_template_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    placeholders: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    condition: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TemplateField(TemplateBase):
    __tablename__ = "template_fields"
    __table_args__ = (
        UniqueConstraint("template_id", "field_key", name="uq_fields_template_key"),
        CheckConstraint(_in("field_type", FIELD_TYPES), name="ck_fields_type"),
        CheckConstraint("field_type <> 'json_array' OR item_schema IS NOT NULL", name="ck_fields_array_schema"),
        Index("ix_template_fields_template_id", "template_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False)
    field_key: Mapped[str] = mapped_column(Text, nullable=False)
    field_label: Mapped[str] = mapped_column(Text, nullable=False)
    field_type: Mapped[str] = mapped_column(Text, nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    validation_rule: Mapped[Optional[str]] = mapped_column(Text)
    example_value: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[Optional[str]] = mapped_column(Text)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    depends_on: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    item_schema: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TemplateCondition(TemplateBase):
    __tablename__ = "template_conditions"
    __table_args__ = (
        ForeignKeyConstraint(["template_id", "include_section_id"],
                             ["template_sections.template_id", "template_sections.section_id"],
                             ondelete="RESTRICT", name="fk_conditions_include_section"),
        ForeignKeyConstraint(["template_id", "exclude_section_id"],
                             ["template_sections.template_id", "template_sections.section_id"],
                             ondelete="RESTRICT", name="fk_conditions_exclude_section"),
        CheckConstraint("exclude_section_id IS NULL OR include_section_id <> exclude_section_id",
                        name="ck_conditions_not_same_section"),
        Index("ix_template_conditions_template_id", "template_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False)
    condition_key: Mapped[str] = mapped_column(Text, nullable=False)
    condition_operator: Mapped[str] = mapped_column(Text, nullable=False)
    condition_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    include_section_id: Mapped[str] = mapped_column(Text, nullable=False)
    exclude_section_id: Mapped[Optional[str]] = mapped_column(Text)
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


Index("uq_conditions_rule", TemplateCondition.template_id, TemplateCondition.condition_key,
      TemplateCondition.condition_value, TemplateCondition.include_section_id,
      func.coalesce(TemplateCondition.exclude_section_id, ""), unique=True)


class AiSectionRule(TemplateBase):
    __tablename__ = "ai_section_rules"
    __table_args__ = (
        ForeignKeyConstraint(["template_id", "section_id"],
                             ["template_sections.template_id", "template_sections.section_id"],
                             ondelete="RESTRICT", name="fk_ai_rules_section"),
        UniqueConstraint("template_id", "section_id", name="uq_ai_rules_template_section"),
        CheckConstraint("jsonb_typeof(required_inputs) = 'array' AND jsonb_array_length(required_inputs) > 0",
                        name="ck_ai_rules_inputs"),
        CheckConstraint("cardinality(must_not_include) > 0", name="ck_ai_rules_must_not"),
        Index("ix_ai_section_rules_template_id", "template_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False)
    section_id: Mapped[str] = mapped_column(Text, nullable=False)
    section_name: Mapped[str] = mapped_column(Text, nullable=False)
    placeholder: Mapped[str] = mapped_column(Text, nullable=False)
    required_inputs: Mapped[list] = mapped_column(JSONB, nullable=False)
    approved_clause_types: Mapped[list] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    drafting_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    must_not_include: Mapped[list] = mapped_column(ARRAY(Text), nullable=False)
    validation_rules: Mapped[list] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    requires_lawyer_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TemplateAuditLog(TemplateBase):
    __tablename__ = "template_audit_logs"
    __table_args__ = (
        CheckConstraint(_in("action", AUDIT_ACTIONS), name="ck_audit_action"),
        Index("ix_template_audit_logs_template_id", "template_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    old_value: Mapped[Optional[dict]] = mapped_column(JSONB)
    new_value: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
