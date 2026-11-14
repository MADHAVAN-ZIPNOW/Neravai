"""Saves a validated petition template and all its parts in one database transaction.
The DOCX goes to local disk: it is written first as a temp file, moved into place just before the commit, and
put back (or removed) if anything fails."""
import hashlib
import json
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.petition.db.template_repository import TemplateRepository
from app.petition.schemas.template_schema import CheckResult, SaveResult, TemplateDocument
from app.petition.services.local_template_storage import DocxInvalid, LocalTemplateStorage, check_docx
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, InvalidPetitionType,
                                           normalize_jurisdiction, normalize_language, normalize_petition_type)
from app.petition.services.template_validation import run_checks


class TemplateInvalid(Exception):
    def __init__(self, checks: list[CheckResult]) -> None:
        super().__init__("Template failed validation")
        self.checks = checks


class TemplateConflict(Exception):
    """Same template_name and version already stored."""


class TemplateLocked(Exception):
    """An approved template cannot be replaced."""


def _fingerprint(raw_json: dict) -> str:
    text = json.dumps(raw_json, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalize(document: TemplateDocument) -> dict:
    """Store the values the selection rules compare against; the original JSON is kept as uploaded."""
    meta = document.template_metadata
    try:
        return {"petition_type": normalize_petition_type(meta.petition_type),
                "jurisdiction": normalize_jurisdiction(meta.jurisdiction),
                "language": normalize_language(meta.language)}
    except (InvalidPetitionType, InvalidJurisdiction, InvalidLanguage) as exc:
        raise TemplateInvalid([CheckResult(check_name="petition_type, jurisdiction and language can be selected",
                                           status="fail", details=str(exc))]) from exc


def save_template(session: Session, document: TemplateDocument, raw_json: dict, docx: Optional[bytes],
                  actor: str, allow_update: bool, storage: Optional[LocalTemplateStorage] = None) -> SaveResult:
    """One transaction: parent row, children, audit log. Any failure rolls back the database and the file."""
    failed = [c for c in run_checks(document) if c.status == "fail"]
    if failed:
        raise TemplateInvalid(failed)
    normalized = _normalize(document)
    if docx is not None:
        check_docx(docx)
    storage = storage or LocalTemplateStorage()
    meta, repo = document.template_metadata, TemplateRepository(session)
    staged = None
    try:
        with session.begin():
            existing = repo.find_for_update(meta.template_name, meta.version)
            if existing is not None and not allow_update:
                raise TemplateConflict(f"{meta.template_name} version {meta.version} already exists")
            if existing is not None and existing.status == "approved":
                raise TemplateLocked("Approved templates cannot be replaced; upload a new version instead")
            if existing is None and docx is None:
                raise DocxInvalid("A DOCX file is required when creating a template")
            old_value, action = None, "create"
            if existing is None:
                row = repo.insert_template(document, raw_json, actor, normalized)
            else:
                action = "update"
                old_value = {"status": existing.status, "file_path": existing.file_path,
                             "raw_template_json": existing.raw_template_json}
                repo.delete_children(existing.id)
                row = repo.update_template(existing, document, raw_json, normalized)
            counts = repo.add_children(row.id, document)
            if docx is not None:
                staged = storage.stage(docx, meta.template_name, meta.version)
                staged.promote()
                row.file_path = staged.relative
            repo.add_audit(row.id, action, actor, old_value, {
                "template_name": meta.template_name, "version": meta.version, "status": meta.status,
                "file_path": row.file_path, "json_sha256": _fingerprint(raw_json), **counts})
            result = SaveResult(template_id=row.id, template_name=meta.template_name, version=meta.version,
                                status=meta.status, file_path=row.file_path, action=action, counts=counts)
    except IntegrityError as exc:
        _undo(staged)
        if "uq_templates_name_version" in str(exc.orig):
            raise TemplateConflict(f"{meta.template_name} version {meta.version} already exists") from exc
        raise
    except Exception:
        _undo(staged)
        raise
    if staged is not None:
        staged.finish()
    return result


def _undo(staged) -> None:
    if staged is not None:
        staged.undo()
