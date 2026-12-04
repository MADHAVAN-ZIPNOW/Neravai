"""Builds what the screen shows for a case: template, field checklist, missing items and whether it can be
generated. No model is involved."""
import uuid
from typing import Optional

from app.petition.db.case_models import Case
from app.petition.db.template_definition_repository import TemplateDefinition
from app.petition.db.template_selection_repository import TemplateRecord
from app.petition.schemas.chat_schema import CaseView, FieldView
from app.petition.schemas.template_select_schema import TemplateSummary
from app.petition.services import case_facts as cf
from app.petition.services.template_selection_service import older_versions
from app.petition.services.field_labels import CHAT_FIELDS, HIDDEN_FIELDS, labels_for
from app.petition.services.template_fact_extractor import SKIP_TYPES, uses_generic_flow

CORE_FIELDS = ("petition_type", "jurisdiction", "language")


def summary(record: TemplateRecord, siblings: Optional[list[TemplateRecord]] = None) -> TemplateSummary:
    return TemplateSummary(template_id=record.template_id, template_name=record.template_name, version=record.version,
                           jurisdiction=record.jurisdiction, language=record.language, file_path=record.file_path,
                           variant_label=record.variant_label, variant_description=record.variant_description,
                           older_versions=older_versions(record, siblings or []))


def core_missing(case: Case) -> list[str]:
    return [k for k in CORE_FIELDS if not getattr(case, k)]


def build_case_view(case: Case, definition: Optional[TemplateDefinition], options: list[TemplateRecord],
                    latest_document_id: Optional[uuid.UUID]) -> CaseView:
    values = cf.effective_fields(case.case_data or {})
    fields: list[FieldView] = []
    missing = core_missing(case)
    problems: list[str] = []
    if definition is not None:
        by_key = {d.key: d for d in definition.fields}
        required = set(cf.required_keys(definition.fields, values))
        missing = [k for k in cf.missing_keys(definition.fields, values)]
        problems = cf.validate_dates(values)
        generic = uses_generic_flow(definition)  # any other petition type: the chat asks for every field the template needs
        for d in definition.fields:
            if d.key in HIDDEN_FIELDS:
                continue
            english, tamil = (d.label, d.label) if generic else labels_for(d.key, d.label)  # divorce wording only for divorce
            is_required = d.key in required
            fields.append(FieldView(key=d.key, label_en=english, label_ta=tamil, type=d.type, required=is_required,
                                    missing=d.key in missing, value=values.get(d.key),
                                    options=cf.enum_values(d) if d.type == "enum" else [],
                                    group="chat" if d.key in CHAT_FIELDS or (generic and d.type not in SKIP_TYPES) else "form"))
        missing = [k for k in missing if k in by_key]
    if definition is None or not uses_generic_flow(definition):  # other templates keep their own field order
        fields.sort(key=lambda f: CHAT_FIELDS.index(f.key) if f.key in CHAT_FIELDS else len(CHAT_FIELDS))  # stable: the rest keep template order
    chosen = (case.case_data or {}).get("template_option_ids") or []
    shown = [o for o in options if (not chosen or o.template_id in chosen)] if case.status != "no_template" else options
    template = None
    if definition is not None:
        template = TemplateSummary(template_id=definition.template_id, template_name=definition.name,
                                   version=definition.version, jurisdiction=definition.jurisdiction,
                                   language=definition.language, file_path=None)
    can_generate = definition is not None and not missing and not problems
    return CaseView(id=case.id, status=case.status, petition_type=case.petition_type, jurisdiction=case.jurisdiction,
                    language=case.language, template=template,
                    template_status=definition.status if definition else None,
                    template_options=[summary(o, options) for o in shown] if definition is None else [],
                    fields=fields, missing=missing, date_problems=problems, can_generate=can_generate,
                    latest_document_id=latest_document_id)
