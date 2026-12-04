"""The lawyer's steps after a build: adjust the details, save the draft as a stored template (a new template, a new
variant or a new version), and approve it for use. Saving goes through the same template service and the same
validation as the upload endpoint, so a built template is held to exactly the rules of a hand-made one."""
import uuid
import copy
from dataclasses import asdict
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.petition.builder import extract_cache, source_storage
from app.petition.builder.base_docx import blank_base_docx
from app.petition.builder.identify import Identity
from app.petition.builder.match import Candidate, fingerprint, suggest
from app.petition.builder.naming import resolve
from app.petition.db.build_models import TemplateBuild
from app.petition.db.build_repository import BuildRepository
from app.petition.db.template_models import Template
from app.petition.db.template_repository import TemplateRepository
from app.petition.schemas.builder_schema import BuildEditRequest
from app.petition.schemas.template_schema import SaveResult, TemplateDocument
from app.petition.services import template_service
from app.petition.services.build_edit import EDITS_KEY, apply_edits
from app.petition.services.build_service import BuildError, get_owned
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, normalize_jurisdiction,
                                                    normalize_language)

APPROVABLE = ("draft", "ready_for_legal_review")


def edit_build(session: Session, user: str, build_id: uuid.UUID, is_admin: bool, request: BuildEditRequest) -> TemplateBuild:
    changes = request.model_dump(exclude_none=True)
    with session.begin():
        row = get_owned(session, user, build_id, is_admin)
        if row.status != "ready_for_review":
            raise BuildError(409, "Only a build that is ready for review can be changed")
        try:
            if "jurisdiction" in changes:
                changes["jurisdiction"] = normalize_jurisdiction(changes["jurisdiction"])
            if "language" in changes:
                changes["language"] = normalize_language(changes["language"])
        except (InvalidJurisdiction, InvalidLanguage) as exc:
            raise BuildError(422, str(exc)) from exc
        if changes.get("decision") == "new_version" and not (changes.get("base_template_id") or (row.decisions or {}).get(
                "base_template_id") or (row.report.get("match") or {}).get("base_template_id")):
            raise BuildError(422, "A new version needs the template it continues (base_template_id)")
        BuildRepository(session).set_decisions(build_id, {**(row.decisions or {}), **changes})
        session.expire_all()
        return BuildRepository(session).get(build_id)


def _identity(row: TemplateBuild) -> Identity:
    report_identity = row.report["identity"]
    decisions = row.decisions or {}
    return Identity(decisions.get("petition_type") or report_identity["petition_type"], report_identity["petition_type_confidence"],
                    None, "Sub Court", (decisions.get("language") or report_identity["language"]).lower(), [])


def fresh_match(session: Session, row: TemplateBuild) -> dict:
    """The comparison with the templates stored RIGHT NOW. The one made when the build was created is out of date as soon as
    a template of the same kind is saved (10 petitions built together from an empty database all start as 'new template');
    this redoes it, so the next one is seen as a duplicate, a new version or a new variant of what was just saved."""
    report = row.report or {}
    edited = apply_edits(row.draft_json or {}, (row.decisions or {}).get(EDITS_KEY, {}))
    sections = [(s["section_id"], s["cleaned_template_text"]) for s in edited.get("document_structure", [])]
    if not sections or "identity" not in report:
        return report.get("match") or {}
    identity = _identity(row)
    found = BuildRepository(session).candidates(identity.petition_type, identity.language.capitalize())
    return asdict(suggest(sections, found))


def final_identity(session: Session, row: TemplateBuild) -> dict:
    """What the template would be called and where it would go, from the comparison now and the lawyer's choices."""
    report, decisions = row.report or {}, row.decisions or {}
    match = fresh_match(session, row)
    decision = decisions.get("decision") or ("new_template" if match.get("decision") == "duplicate" else match.get("decision")) \
        or "new_template"
    if match.get("decision") == "duplicate" and not decisions.get("decision"):
        raise BuildError(409, "The standard wording is identical to a stored template. Choose 'new variant' or 'new version' "
                              "only if it really differs; otherwise discard this build.")
    identity = _identity(row)
    repo = BuildRepository(session)
    base: Optional[Candidate] = None
    if decision == "new_version":
        wanted = decisions.get("base_template_id") or match.get("base_template_id")
        base = next((c for c in repo.candidates(identity.petition_type, identity.language.capitalize())
                     if c.template_id == wanted), None)
        if base is None:
            raise BuildError(409, "The template this should continue was not found (same petition type and language)")
    label = decisions.get("variant_label") or (
        None if decision != "new_variant" else f"Variant {len(repo.candidates(identity.petition_type, identity.language.capitalize())) + 1}")
    name, version = resolve(decision, identity, base.template_name if base else None, base.version if base else None,
                            label, repo.existing_names())
    jurisdiction = decisions.get("jurisdiction") or report["identity"]["jurisdiction"]
    return {"name": name, "version": version, "decision": decision, "label": label or (base.variant_label if base else None),
            "description": decisions.get("variant_description"), "petition_type": identity.petition_type,
            "language": identity.language.capitalize(), "jurisdiction": jurisdiction}


def _document_for_save(draft: dict, final: dict, status: str) -> tuple[dict, TemplateDocument]:
    raw = copy.deepcopy(draft)
    meta = raw["template_metadata"]
    meta.update(template_name=final["name"], version=final["version"], petition_type=final["petition_type"],
                jurisdiction=final["jurisdiction"], language=final["language"], status=status)
    raw["validation_summary"].update(template_name=final["name"], final_version=final["version"], status=status)
    return raw, TemplateDocument.model_validate(raw)


def save_build(session: Session, user: str, build_id: uuid.UUID, is_admin: bool, status: str) -> tuple[SaveResult, dict]:
    row = get_owned(session, user, build_id, is_admin)
    report = row.report or {}
    blockers = [f for f in report.get("flags", []) if f["severity"] == "blocker" and f["code"] != "duplicate_template"]
    failed = [c for c in report.get("checks", []) if c["status"] == "fail"]
    if row.status != "ready_for_review" or blockers or failed:
        raise BuildError(409, "This build cannot be saved: it is not ready, or a required check failed")
    final = final_identity(session, row)
    draft = apply_edits(row.draft_json, (row.decisions or {}).get(EDITS_KEY, {}))
    source_path = row.source_path  # read now: rollback expires the row
    session.rollback()  # end the read transaction: save_template opens its own
    raw, document = _document_for_save(draft, final, status)
    pairs = [(s["section_id"], s["cleaned_template_text"]) for s in raw["document_structure"]]
    try:
        result = template_service.save_template(session, document, raw, blank_base_docx(), user, allow_update=False)
    except template_service.TemplateInvalid as exc:
        raise BuildError(422, "The template failed validation: " + "; ".join(
            f"{c.check_name}: {c.details}" for c in exc.checks)[:300]) from exc
    except template_service.TemplateConflict as exc:
        raise BuildError(409, str(exc)) from exc
    with session.begin():
        repo = BuildRepository(session)
        repo.tag_template(result.template_id, final["label"], final["description"], fingerprint(pairs), build_id)
        repo.mark(build_id, "saved", result.template_id, source_path=None)
        repo.add_event(build_id, "save", "done", f"{final['name']} v{final['version']}", 0)
    extract_cache.delete(build_id)
    source_storage.delete(source_path)
    return result, final


def publish_build(session: Session, user: str, build_id: uuid.UUID, is_admin: bool) -> SaveResult:
    """One step for an upload that is NOT the same as a stored template: save it as the suggested new template, variant or
    version and approve it, so users can use it in production. Admin only (checked by the router). If the build is blocked
    or identical to a stored template, nothing is saved."""
    result, _final = save_build(session, user, build_id, is_admin, "draft")
    approve_template(session, user, result.template_id)
    return result.model_copy(update={"status": "approved"})


def approve_template(session: Session, actor: str, template_id: uuid.UUID) -> Template:
    """A lawyer action: status approved, approved_by set (the database requires both together). Admin only (checked by the router)."""
    with session.begin():
        row = session.execute(select(Template).where(Template.id == template_id).with_for_update()).scalar_one_or_none()
        if row is None:
            raise BuildError(404, "Not found")
        if row.status not in APPROVABLE:
            raise BuildError(409, "This template is already approved")
        session.execute(update(Template).where(Template.id == template_id).values(status="approved", approved_by=actor))
        TemplateRepository(session).add_audit(template_id, "update", actor, {"status": row.status}, {"status": "approved"})
        session.expire_all()
        return session.get(Template, template_id)
