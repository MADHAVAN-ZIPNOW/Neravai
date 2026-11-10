"""Chooses a template for a case from its facts, with the rule-based selection service. No model decides this.
Draft templates are used only in development or test (see ai_settings.usable_template_statuses).

If the request names a kind of petition (for example 'a divorce') and exactly one usable template of that kind
exists, that template is used, and its state and language fill in what the lawyer did not say."""
from dataclasses import dataclass, field
from typing import Literal, Optional

from app.petition.core.ai_settings import usable_template_statuses
from app.petition.db.case_models import Case
from app.petition.schemas.template_select_schema import SelectRequest, TemplateSummary
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, normalize_jurisdiction,
                                           normalize_language)
from app.petition.services.template_intake_classifier import classify
from app.petition.services.template_selection_service import TemplateSelectionService, version_key

Kind = Literal["selected", "multiple", "not_found", "not_approved", "incomplete"]
MIN_TYPE_CONFIDENCE = 0.90  # below this the petition type is too general to pick a template by itself


@dataclass
class SelectionOutcome:
    kind: Kind
    templates: list[TemplateSummary] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    assumed: bool = False  # True when the only template of the kind was used without the lawyer naming it


def _sentence(facts: dict, latest_text: str) -> str:
    return " ".join([latest_text, facts.get("petition_type") or "", " ".join(facts.get("grounds") or [])])


def resolve_petition_type(case: Case, facts: dict, latest_text: str) -> Optional[str]:
    """The petition-type code. Once found it is kept; a general request such as 'a divorce' is not enough."""
    if case.petition_type:
        return case.petition_type
    result = classify(_sentence(facts, latest_text), None)
    return result.petition_type if result.petition_type and result.confidence >= MIN_TYPE_CONFIDENCE else None


def _clean(value: Optional[str]) -> Optional[str]:
    return value.replace("_", " ") if value else value  # the model sometimes writes 'tamil_nadu'


def _normalised(facts: dict, stated_state: Optional[str], stated_language: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Jurisdiction and language from the facts, else from what the request itself says."""
    try:
        jurisdiction = normalize_jurisdiction(_clean(facts.get("jurisdiction")) or stated_state) \
            if (facts.get("jurisdiction") or stated_state) else None
    except InvalidJurisdiction:
        jurisdiction = None
    try:
        wanted = facts.get("language") or stated_language
        language = normalize_language(wanted) if wanted else None
    except InvalidLanguage:  # 'mixed' cannot choose a template: the lawyer picks Tamil or English
        language = None
    return jurisdiction, language


def _only_template(repository, prefix: Optional[str]):
    """The one usable template whose petition type starts with prefix (newest version), or None."""
    if not prefix:
        return None
    found = [r for r in repository.list_templates(usable_template_statuses()) if r.petition_type.startswith(prefix)]
    newest: dict = {}
    for record in sorted(found, key=lambda r: version_key(r.version)):
        newest[record.template_name] = record
    return next(iter(newest.values())) if len(newest) == 1 else None


def run_selection(repository, case: Case, facts: dict, latest_text: str, user: str) -> SelectionOutcome:
    """Updates the case's petition_type, jurisdiction, language, template and status."""
    stated = classify(_sentence(facts, latest_text), None)
    petition_type = resolve_petition_type(case, facts, latest_text)
    jurisdiction, language = _normalised(facts, stated.jurisdiction, stated.language)
    assumed = False
    if None in (petition_type, jurisdiction, language):
        family = petition_type or (stated.petition_type or "").split("_")[0] or None
        only = _only_template(repository, family)
        if only is not None:
            petition_type = petition_type or only.petition_type
            jurisdiction, language = jurisdiction or only.jurisdiction, language or only.language
            assumed = True
    case.petition_type, case.jurisdiction = petition_type, jurisdiction
    case.language = language.lower() if language else None
    missing = [name for name, value in (("petition_type", petition_type), ("jurisdiction", jurisdiction),
                                        ("language", language)) if value is None]
    if missing:
        return SelectionOutcome("incomplete", missing=missing)
    service = TemplateSelectionService(repository, usable_template_statuses())
    answer = service.select(SelectRequest(petition_type=petition_type, jurisdiction=jurisdiction,
                                          language=language), user)
    data = dict(case.case_data or {})
    data.pop("template_option_ids", None)
    if answer.status == "template_selected":
        case.template_id, case.template_version, case.status = answer.template.template_id, answer.template.version, "collecting"
        case.case_data = data
        return SelectionOutcome("selected", [answer.template], assumed=assumed)
    case.template_id, case.template_version = None, None
    if answer.status == "multiple_templates_found":
        data["template_option_ids"] = [t.template_id for t in answer.templates]
        case.case_data, case.status = data, "template_choice_needed"
        return SelectionOutcome("multiple", answer.templates)
    case.case_data, case.status = data, "no_template"
    return SelectionOutcome("not_approved" if answer.status == "template_not_approved" else "not_found")
