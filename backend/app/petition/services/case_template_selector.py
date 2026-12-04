"""Chooses a template for a case from its facts, with the rule-based selection service. No model decides this.
Draft templates are used only in development or test (see ai_settings.usable_template_statuses).

If the request names a kind of petition (for example 'a divorce') and exactly one usable template of that kind
exists, that template is used, and its state and language fill in what the lawyer did not say."""
from dataclasses import dataclass, field
import uuid
from typing import Literal, Optional

from app.petition.core.ai_settings import usable_template_statuses
from app.petition.db.case_models import Case
from app.petition.schemas.template_select_schema import SelectRequest, TemplateSummary
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, normalize_jurisdiction,
                                           normalize_language)
from app.petition.services.template_intake_classifier import classify
from app.petition.services.template_question import PENDING_KEY, Question, build_question
from app.petition.services.template_selection_service import TemplateSelectionService, version_key

Kind = Literal["selected", "multiple", "not_found", "not_approved", "incomplete"]
MIN_TYPE_CONFIDENCE = 0.90  # below this the petition type is too general to pick a template by itself


@dataclass
class SelectionOutcome:
    kind: Kind
    templates: list[TemplateSummary] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    assumed: bool = False  # True when the only template of the kind was used without the lawyer naming it
    question: Optional[Question] = None  # what to ask next, with the real options, when no template is chosen yet
    others: int = 0  # other matching templates (variants) that were NOT used; shown only if the lawyer asks for another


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


def _default_template(repository, templates: list[TemplateSummary]) -> TemplateSummary:
    """The variant used when several fit: an approved one before a draft, then the one that was stored first (the original)."""
    def rank(template: TemplateSummary) -> tuple[int, uuid.UUID]:
        record = repository.get_record(template.template_id)
        return (0 if record is not None and record.status == "approved" else 1, template.template_id)

    return min(templates, key=rank)


def _with_question(outcome: SelectionOutcome, repository, case: Case, petition_type: Optional[str],
                   jurisdiction: Optional[str], language: Optional[str]) -> SelectionOutcome:
    """Adds the numbered question to ask and remembers it on the case, so a reply of '2' can be understood."""
    records = repository.list_templates(usable_template_statuses())
    outcome.question = build_question(outcome.kind, outcome.missing, records, petition_type, jurisdiction, language,
                                      outcome.templates)
    data = dict(case.case_data or {})
    if outcome.question:
        data[PENDING_KEY] = outcome.question.to_data()
    else:
        data.pop(PENDING_KEY, None)
    case.case_data = data
    return outcome


def _single_choices(repository, petition_type: Optional[str], jurisdiction: Optional[str],
                    language: Optional[str]) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """A question with only one possible answer is never asked: that answer is used (e.g. the only state is Tamil Nadu)."""
    records = None
    for _ in range(3):
        missing = [n for n, v in (("petition_type", petition_type), ("jurisdiction", jurisdiction), ("language", language)) if v is None]
        if not missing:
            break
        records = records if records is not None else repository.list_templates(usable_template_statuses())
        question = build_question("incomplete", missing, records, petition_type, jurisdiction, language, [])
        if question is None or len(question.options) != 1:
            break
        only = question.options[0]
        if question.field == "petition_type":
            petition_type = only
        elif question.field == "language":
            language = str(only).capitalize()
        else:
            jurisdiction = f"{only}, India - Sub Court"  # matched by state, as for a numbered answer
    return petition_type, jurisdiction, language


def run_selection(repository, case: Case, facts: dict, latest_text: str, user: str) -> SelectionOutcome:
    """Updates the case's petition_type, jurisdiction, language, template and status."""
    stated = classify(_sentence(facts, latest_text), None)
    petition_type = resolve_petition_type(case, facts, latest_text)
    jurisdiction, language = _normalised(facts, stated.jurisdiction, stated.language)
    # what the lawyer said earlier in the chat still counts: a later message may only answer one question
    jurisdiction = jurisdiction or case.jurisdiction
    language = language or (case.language.capitalize() if case.language in ("tamil", "english") else None)
    assumed = False
    if None in (petition_type, jurisdiction, language):
        family = petition_type or (stated.petition_type or "").split("_")[0] or None
        only = _only_template(repository, family)
        if only is not None:
            petition_type = petition_type or only.petition_type
            jurisdiction, language = jurisdiction or only.jurisdiction, language or only.language
            assumed = True
    petition_type, jurisdiction, language = _single_choices(repository, petition_type, jurisdiction, language)
    case.petition_type, case.jurisdiction = petition_type, jurisdiction
    case.language = language.lower() if language else None
    missing = [name for name, value in (("petition_type", petition_type), ("jurisdiction", jurisdiction),
                                        ("language", language)) if value is None]
    if missing:
        return _with_question(SelectionOutcome("incomplete", missing=missing), repository, case, petition_type, jurisdiction, language)
    service = TemplateSelectionService(repository, usable_template_statuses())
    answer = service.select(SelectRequest(petition_type=petition_type, jurisdiction=jurisdiction,
                                          language=language), user)
    data = dict(case.case_data or {})
    data.pop("template_option_ids", None)
    data.pop(PENDING_KEY, None)  # re-added below if there is still something to ask
    if answer.status == "template_selected":
        case.template_id, case.template_version, case.status = answer.template.template_id, answer.template.version, "collecting"
        case.case_data = data
        return SelectionOutcome("selected", [answer.template], assumed=assumed)
    case.template_id, case.template_version = None, None
    if answer.status == "multiple_templates_found":
        # Several variants fit. The lawyer is NOT asked to choose: the default one is used, and the others are offered
        # only if the lawyer asks for another version or format (see template_question.other_templates_question).
        chosen = _default_template(repository, answer.templates)
        case.template_id, case.template_version, case.status = chosen.template_id, chosen.version, "collecting"
        case.case_data = data
        return SelectionOutcome("selected", [chosen], assumed=assumed, others=len(answer.templates) - 1)
    case.case_data, case.status = data, "no_template"
    return SelectionOutcome("not_approved" if answer.status == "template_not_approved" else "not_found")
