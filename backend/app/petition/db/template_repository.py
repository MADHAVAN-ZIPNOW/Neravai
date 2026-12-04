"""Database access for stored petition templates. All queries use ORM bindings, never string SQL."""
import uuid
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.petition.db.template_models import (AiSectionRule, Template, TemplateAuditLog, TemplateCondition, TemplateField,
                                    TemplateSection)
from app.petition.schemas.template_schema import DEFAULT_ITEM_SCHEMAS, TemplateDocument, TemplateFieldIn


def _item_schema(field: TemplateFieldIn) -> Optional[dict]:
    if field.field_type != "json_array":
        return None
    return field.item_schema or DEFAULT_ITEM_SCHEMAS.get(field.field_key)


class TemplateRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def find_for_update(self, template_name: str, version: str) -> Optional[Template]:
        """Lock the row so two uploads of the same name and version cannot interleave."""
        stmt = select(Template).where(Template.template_name == template_name, Template.version == version)
        return self.session.execute(stmt.with_for_update()).scalar_one_or_none()

    def insert_template(self, doc: TemplateDocument, raw_json: dict, actor: str, normalized: dict) -> Template:
        """normalized holds the petition_type code, jurisdiction and language in the form used for selection."""
        meta = doc.template_metadata
        row = Template(
            template_name=meta.template_name, petition_type=normalized["petition_type"],
            jurisdiction=normalized["jurisdiction"], language=normalized["language"],
            version=meta.version, status=meta.status,
            source_document_id=meta.source_document_id, template_summary=meta.template_summary,
            raw_template_json=raw_json, created_by=actor)
        self.session.add(row)
        self.session.flush()
        return row

    def update_template(self, row: Template, doc: TemplateDocument, raw_json: dict, normalized: dict) -> Template:
        meta = doc.template_metadata
        row.petition_type, row.jurisdiction = normalized["petition_type"], normalized["jurisdiction"]
        row.language = normalized["language"]
        row.status, row.source_document_id = meta.status, meta.source_document_id
        row.template_summary, row.raw_template_json = meta.template_summary, raw_json
        self.session.flush()
        return row

    def delete_children(self, template_id: uuid.UUID) -> None:
        """Children go first: conditions and AI rules point at sections (ON DELETE RESTRICT)."""
        for model in (TemplateCondition, AiSectionRule, TemplateField, TemplateSection):
            self.session.execute(delete(model).where(model.template_id == template_id))
        self.session.flush()

    def add_children(self, template_id: uuid.UUID, doc: TemplateDocument) -> dict[str, int]:
        sections = [TemplateSection(
            template_id=template_id, section_id=s.section_id, section_name=s.section_name,
            section_order=s.section_order, section_type=s.section_type, original_text=s.original_text,
            cleaned_template_text=s.cleaned_template_text, placeholders=s.placeholders, is_required=s.is_required,
            condition=s.condition.model_dump(mode="json"), notes=s.notes) for s in doc.document_structure]
        self.session.add_all(sections)
        self.session.flush()  # sections must exist before rows that reference them
        fields = [TemplateField(
            template_id=template_id, field_key=f.field_key, field_label=f.field_label, field_type=f.field_type,
            is_required=f.is_required, validation_rule=f.validation_rule, example_value=f.example_value,
            source=f.source, sensitive=f.sensitive, depends_on=f.depends_on.model_dump(mode="json"),
            item_schema=_item_schema(f)) for f in doc.template_fields]
        conditions = [TemplateCondition(
            template_id=template_id, condition_key=c.condition_key, condition_operator=c.condition_operator,
            condition_value=c.condition_value, include_section_id=c.include_section_id,
            exclude_section_id=c.exclude_section_id, description=c.description) for c in doc.conditional_logic]
        rules = [AiSectionRule(
            template_id=template_id, section_id=r.section_id, section_name=r.section_name, placeholder=r.placeholder,
            required_inputs=r.required_inputs, approved_clause_types=r.approved_clause_types,
            drafting_instructions=r.drafting_instructions, must_not_include=r.must_not_include,
            validation_rules=r.validation_rules, requires_lawyer_approval=r.requires_lawyer_approval)
            for r in doc.ai_generated_sections]
        for batch in (fields, conditions, rules):
            self.session.add_all(batch)
        self.session.flush()
        return {"sections": len(sections), "fields": len(fields), "conditions": len(conditions),
                "ai_rules": len(rules)}

    def add_audit(self, template_id: uuid.UUID, action: str, actor: str, old_value: Optional[Any],
                  new_value: Optional[Any]) -> None:
        self.session.add(TemplateAuditLog(template_id=template_id, action=action, actor_id=actor,
                                          old_value=old_value, new_value=new_value))
        self.session.flush()
