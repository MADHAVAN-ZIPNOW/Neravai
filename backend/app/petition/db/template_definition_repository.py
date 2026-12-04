"""Loads one stored template (sections, fields, rules) as plain read-only objects for the renderer."""
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.petition.db.template_models import AiSectionRule, Template, TemplateCondition, TemplateField, TemplateSection


@dataclass(frozen=True)
class FieldDef:
    key: str
    label: str
    type: str
    required: bool
    rule: str
    depends_on_key: Optional[str]
    depends_on_value: Any
    sensitive: bool


@dataclass(frozen=True)
class SectionDef:
    section_id: str
    name: str
    order: int
    type: str
    text: str
    condition_key: Optional[str]
    condition_value: Any


@dataclass(frozen=True)
class RuleDef:
    condition_key: str
    operator: str
    value: Any
    include_section_id: str
    exclude_section_id: Optional[str]


@dataclass(frozen=True)
class TemplateDefinition:
    template_id: uuid.UUID
    name: str
    version: str
    status: str
    jurisdiction: str
    language: str
    file_path: Optional[str]
    sections: list[SectionDef]
    fields: list[FieldDef]
    rules: list[RuleDef]
    ai_section_ids: frozenset[str]


class TemplateDefinitionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def load(self, template_id: uuid.UUID) -> Optional[TemplateDefinition]:
        template = self.session.get(Template, template_id)
        if template is None:
            return None
        run = self.session.execute
        sections = run(select(TemplateSection).where(TemplateSection.template_id == template_id)
                       .order_by(TemplateSection.section_order)).scalars().all()
        fields = run(select(TemplateField).where(TemplateField.template_id == template_id)
                     .order_by(TemplateField.id)).scalars().all()
        rules = run(select(TemplateCondition).where(TemplateCondition.template_id == template_id)
                    .order_by(TemplateCondition.id)).scalars().all()
        ai_ids = run(select(AiSectionRule.section_id).where(AiSectionRule.template_id == template_id)).scalars().all()
        return TemplateDefinition(
            template_id=template.id, name=template.template_name, version=template.version, status=template.status,
            jurisdiction=template.jurisdiction, language=template.language, file_path=template.file_path,
            sections=[SectionDef(s.section_id, s.section_name, s.section_order, s.section_type,
                                 s.cleaned_template_text, (s.condition or {}).get("condition_key"),
                                 (s.condition or {}).get("condition_value")) for s in sections],
            fields=[FieldDef(f.field_key, f.field_label, f.field_type, f.is_required, f.validation_rule or "",
                             (f.depends_on or {}).get("field_key"), (f.depends_on or {}).get("value"), f.sensitive)
                    for f in fields],
            rules=[RuleDef(r.condition_key, r.condition_operator, r.condition_value, r.include_section_id,
                           r.exclude_section_id) for r in rules],
            ai_section_ids=frozenset(ai_ids))
