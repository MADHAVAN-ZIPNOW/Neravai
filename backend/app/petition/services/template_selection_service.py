"""Chooses a stored template with database rules only. No AI model is involved and no template ID is ever
produced by a model. Only approved templates can be selected."""
import logging
from typing import Optional

from sqlalchemy.exc import SQLAlchemyError

from app.petition.db.template_selection_repository import TemplateRecord, TemplateSelectionRepository
from app.petition.schemas.template_select_schema import OlderVersion, SelectRequest, SelectResponse, TemplateSummary
from app.petition.services.template_catalog import (normalize_jurisdiction, normalize_language, normalize_petition_type,
                                           state_of)

log = logging.getLogger("app.template_selection")
LEVELS = ("exact", "state_fallback", "language_fallback", "type_fallback")
LATEST_VERSION_ONLY = True  # keep only the newest approved version of each template name
NOT_FOUND = "No approved template matches the request"
NOT_APPROVED = "The matching template is not approved for production use"


class TemplateSelectionUnavailable(Exception):
    """The database could not be read."""


def version_key(version: str) -> tuple[int, ...]:
    """'1.10' sorts above '1.9'."""
    return tuple(int(part) if part.isdigit() else 0 for part in version.split("."))


def _level_matches(level: str, record: TemplateRecord, jurisdiction: str, language: str) -> bool:
    if level == "exact":
        return record.jurisdiction == jurisdiction and record.language == language
    if level == "state_fallback":
        return state_of(record.jurisdiction) == state_of(jurisdiction) and record.language == language
    if level == "language_fallback":
        return record.language == language
    return True


def _newest_first(records: list[TemplateRecord]) -> list[TemplateRecord]:
    ordered = sorted(records, key=lambda r: (version_key(r.version), r.template_name), reverse=True)
    if not LATEST_VERSION_ONLY:
        return ordered
    seen, kept = set(), []
    for record in ordered:
        if record.template_name not in seen:
            seen.add(record.template_name)
            kept.append(record)
    return kept


def older_versions(record: TemplateRecord, siblings: list[TemplateRecord]) -> Optional[list[OlderVersion]]:
    """Earlier versions of the same variant, newest first, so a lawyer can still pick one."""
    older = [r for r in siblings if r.template_name == record.template_name and version_key(r.version) < version_key(record.version)]
    return [OlderVersion(template_id=r.template_id, version=r.version)
            for r in sorted(older, key=lambda r: version_key(r.version), reverse=True)] or None


def _summary(record: TemplateRecord, siblings: Optional[list[TemplateRecord]] = None) -> TemplateSummary:
    return TemplateSummary(template_id=record.template_id, template_name=record.template_name,
                           version=record.version, jurisdiction=record.jurisdiction, language=record.language,
                           file_path=record.file_path, variant_label=record.variant_label,
                           variant_description=record.variant_description,
                           older_versions=older_versions(record, siblings or []))


class TemplateSelectionService:
    def __init__(self, repository: TemplateSelectionRepository, allowed_statuses: tuple[str, ...] = ("approved",)) -> None:
        self.repository, self.allowed_statuses = repository, tuple(allowed_statuses)

    def select(self, request: SelectRequest, actor: str) -> SelectResponse:
        """Raises InvalidPetitionType, InvalidJurisdiction or InvalidLanguage for bad input."""
        petition_type = normalize_petition_type(request.petition_type)
        jurisdiction = normalize_jurisdiction(request.jurisdiction)
        language = normalize_language(request.language)
        try:
            records = self.repository.find_by_petition_type(petition_type)
        except SQLAlchemyError as exc:
            log.error("template_select database_error=%s user=%s", type(exc).__name__, actor)
            raise TemplateSelectionUnavailable("Template database is unavailable") from exc
        response, level = self._decide(records, jurisdiction, language)
        self._log(actor, petition_type, jurisdiction, language, request.legal_ground, response, level)
        return response

    def _decide(self, records: list[TemplateRecord], jurisdiction: str, language: str):
        unapproved_seen = False
        for level in LEVELS:
            matches = [r for r in records if _level_matches(level, r, jurisdiction, language)]
            usable = [r for r in matches if r.status in self.allowed_statuses]
            approved = _newest_first(usable)
            unapproved_seen = unapproved_seen or any(r.status not in self.allowed_statuses for r in matches)
            if len(approved) == 1:
                return SelectResponse(status="template_selected", match_level=level,
                                      template=_summary(approved[0], usable)), level
            if approved:
                return SelectResponse(status="multiple_templates_found", match_level=level,
                                      templates=[_summary(r, usable) for r in approved]), level
        if unapproved_seen:
            return SelectResponse(status="template_not_approved", message=NOT_APPROVED), None
        return SelectResponse(status="template_not_found", message=NOT_FOUND, available_templates=[]), None

    @staticmethod
    def _log(actor: str, petition_type: str, jurisdiction: str, language: str, ground: Optional[str],
             response: SelectResponse, level: Optional[str]) -> None:
        """Only codes and template ids are logged: nothing about the client or the case."""
        chosen = [response.template] if response.template else (response.templates or [])
        log.info("template_select user=%s petition_type=%s jurisdiction=%s language=%s ground=%s status=%s "
                 "match_level=%s templates=%s", actor, petition_type, jurisdiction, language, "given" if ground else "-",
                 response.status, level or "-", [f"{t.template_id}:{t.version}" for t in chosen])
