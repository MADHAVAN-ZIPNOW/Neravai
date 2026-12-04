"""Case operations: view, edit, choose a template, and generate the DOCX draft. Every function works only on the
signed-in user's own case (another user's id is reported as 'not found'). Nothing here logs case data."""
import uuid
import copy
import json
import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.petition.core.ai_settings import usable_template_statuses
from app.petition.db.case_models import Case
from app.petition.db.case_repository import CaseRepository
from app.petition.db.template_definition_repository import TemplateDefinition, TemplateDefinitionRepository
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.chat_schema import CaseView, GenerateResponse
from app.petition.services import case_facts as cf
from app.petition.services.case_template_selector import run_selection
from app.petition.services.case_view import build_case_view
from app.petition.services.docx_builder import build_docx
from app.petition.services.field_labels import HIDDEN_FIELDS
from app.petition.services.field_values import InvalidValue, coerce_value
from app.petition.services.generated_storage import GeneratedStorage
from app.petition.services.local_template_storage import LocalTemplateStorage
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, InvalidPetitionType,
                                           normalize_jurisdiction, normalize_language, normalize_petition_type)
from app.petition.services.template_renderer import render
from app.petition.services.ai_section_writer import draft_sections
from app.petition.services.petition_composer import compose
from app.petition.services.petition_proofreader import proofread
from app.petition.services.template_fixes import save_fix_version

log = logging.getLogger("app.cases")
CORE_KEYS = ("petition_type", "jurisdiction", "language")


class CaseNotFound(Exception):
    pass


class InvalidChange(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("Some changes are not valid")
        self.problems = problems


class TemplateNotUsable(Exception):
    """The template does not exist, or is not allowed in this environment (drafts are development-only)."""


class NoTemplateSelected(Exception):
    pass


def own_case(repo: CaseRepository, user: str, case_id: uuid.UUID, lock: bool = False) -> Case:
    case = repo.get_case(user, case_id, lock=lock)
    if case is None:
        raise CaseNotFound()
    return case


def load_definition(session: Session, case: Case) -> Optional[TemplateDefinition]:
    return TemplateDefinitionRepository(session).load(case.template_id) if case.template_id else None


def load_view(session: Session, case: Case) -> CaseView:
    """Also moves a case between 'collecting' and 'ready' as its details become complete."""
    definition = load_definition(session, case)
    options = [] if definition else TemplateSelectionRepository(session).list_templates(usable_template_statuses())
    latest = CaseRepository(session).latest_document(case.id)
    view = build_case_view(case, definition, options, latest.id if latest else None)
    if definition and case.status in ("collecting", "ready"):
        case.status = "ready" if view.can_generate else "collecting"
        view.status = case.status
    return view


def _apply_core(case: Case, data: dict, changes: dict, problems: list[str]) -> bool:
    changed = False
    for key in CORE_KEYS:
        if key not in changes:
            continue
        try:
            value = {"petition_type": normalize_petition_type, "jurisdiction": normalize_jurisdiction,
                     "language": normalize_language}[key](changes[key])
        except (InvalidPetitionType, InvalidJurisdiction, InvalidLanguage) as exc:
            problems.append(f"{key}: {exc}")
            continue
        data["facts"][key] = value.lower() if key == "language" else value
        changed = True
    return changed


def edit_case(session: Session, user: str, case_id: uuid.UUID, changes: dict) -> CaseView:
    with session.begin():
        repo = CaseRepository(session)
        case = own_case(repo, user, case_id, lock=True)
        definition = load_definition(session, case)
        by_key = {d.key: d for d in definition.fields} if definition else {}
        data = copy.deepcopy(case.case_data or {})
        data.setdefault("facts", cf.empty_facts())
        fields, problems = data.setdefault("fields", {}), []
        core_changed = _apply_core(case, data, changes, problems)
        for key, value in changes.items():
            if key in CORE_KEYS:
                continue
            if key not in by_key or key in HIDDEN_FIELDS:
                problems.append(f"{key}: unknown field")
                continue
            try:
                cleaned = coerce_value(by_key[key], value)
            except InvalidValue as exc:
                problems.append(str(exc))
                continue
            fields.pop(key, None) if cleaned is None else fields.__setitem__(key, cleaned)
        if problems:
            raise InvalidChange(problems)
        if fields.get("children") and "has_children" not in changes:
            fields["has_children"] = True
        case.case_data = data
        if core_changed and not data.get("template_manual"):
            case.petition_type = None if "petition_type" in changes else case.petition_type
            case.template_id = case.template_version = None
            run_selection(TemplateSelectionRepository(session), case, data["facts"], "", user)
        return load_view(session, case)


def select_template(session: Session, user: str, case_id: uuid.UUID, template_id: uuid.UUID) -> CaseView:
    with session.begin():
        case = own_case(CaseRepository(session), user, case_id, lock=True)
        record = TemplateSelectionRepository(session).get_record(template_id)
        if record is None or record.status not in usable_template_statuses():
            raise TemplateNotUsable()
        data = dict(case.case_data or {})
        data.pop("template_option_ids", None)
        data.pop("pending_question", None)  # the lawyer answered by clicking
        data["template_manual"] = True
        case.case_data, case.template_id, case.template_version = data, record.template_id, record.version
        case.status = "collecting"
        return load_view(session, case)


def _draft_free_text(session: Session, user: str, case_id: uuid.UUID) -> dict:
    """Claude's drafts of the free-text sections the lawyer left empty; {} when Claude is off, fails, or nothing is needed."""
    with session.begin():
        case = own_case(CaseRepository(session), user, case_id)
        definition = load_definition(session, case)
        values = cf.effective_fields(case.case_data or {})
    if definition is None or cf.missing_keys(definition.fields, values):
        return {}  # the renderer will report what is missing; no point drafting yet
    return draft_sections(definition, values)


def _proofread_first(session: Session, user: str, case_id: uuid.UUID, drafts: dict,
                     fix: Optional[dict] = None) -> tuple[Optional[list], list[str], str]:
    """Renders once without a lock, then Claude writes the petition from the stored template (petition_composer), or, if that
    fails its checks, proofreads the filled-in draft (petition_proofreader). Returns (Claude's blocks or None, notes,
    a snapshot of the case data) so the locked step can use the proofread text only if the case did not change meanwhile."""
    with session.begin():
        case = own_case(CaseRepository(session), user, case_id)
        definition = load_definition(session, case)
        snapshot = json.dumps(case.case_data or {}, sort_keys=True, default=str)
        values = cf.effective_fields(case.case_data or {})
        if definition is None or definition.status not in usable_template_statuses():
            return None, [], snapshot
        try:
            rendered = render(definition, case.case_data or {}, drafts=drafts)
        except Exception:  # noqa: BLE001 - the locked step raises the same error with its proper message
            return None, [], snapshot
    fixes: list = []
    composed = compose(definition, values, rendered.blocks, fixes_out=fixes)  # Claude writes the petition from the stored template
    if composed is not None:
        log.info("petition written case_id=%s writer=composer", case_id)
        if fix is not None and fixes:  # mistakes in the template's own wording: saved after the petition as a new draft version
            fix.update(template_id=definition.template_id, values=values, fixes=fixes)
        return composed[0], composed[1], snapshot
    blocks, notes = proofread(rendered.blocks, values)  # fallback: Claude corrects the filled-in draft
    log.info("petition written case_id=%s writer=%s", case_id, "proofreader" if blocks is not rendered.blocks or notes else "none")
    if blocks is rendered.blocks and not notes:
        return None, [], snapshot  # Claude off or failed: the petition is built as rendered, and not marked proofread
    return blocks, notes, snapshot


def generate_document(session: Session, user: str, case_id: uuid.UUID, template_storage: Optional[LocalTemplateStorage] = None,
                      generated_storage: Optional[GeneratedStorage] = None) -> GenerateResponse:
    """Validates, renders, builds the DOCX and stores it, all in one transaction; the file is removed if the
    database step fails. Raises the renderer's errors for missing details, bad dates or leftover placeholders."""
    template_storage, generated_storage = template_storage or LocalTemplateStorage(), generated_storage or GeneratedStorage()
    drafts = _draft_free_text(session, user, case_id)  # Claude writes before the transaction, so no row is locked meanwhile
    fix: dict = {}
    proofread_blocks, notes, snapshot = _proofread_first(session, user, case_id, drafts, fix)  # also before the lock
    written: Optional[str] = None
    try:
        with session.begin():
            repo = CaseRepository(session)
            case = own_case(repo, user, case_id, lock=True)
            definition = load_definition(session, case)
            if definition is None:
                raise NoTemplateSelected()
            if definition.status not in usable_template_statuses():
                raise TemplateNotUsable()
            result = render(definition, case.case_data or {}, drafts=drafts)  # the lawyer's own gaps are reported first
            template_file = template_storage.get_template_file_path(definition.template_id, lambda _id: definition.file_path)
            unchanged = proofread_blocks is not None and json.dumps(case.case_data or {}, sort_keys=True, default=str) == snapshot
            data = build_docx(template_file, proofread_blocks if unchanged else result.blocks)  # proofread only if the case is the same
            document = repo.add_document(case, user)
            written = generated_storage.write(case.id, document.id, data)
            document.file_path, case.status = written, "generated"
            response = GenerateResponse(document_id=document.id, status="draft", pending_sections=result.pending_sections,
                                        download_url=f"/api/generated-documents/{document.id}/download",
                                        proofread=unchanged, review_notes=notes if unchanged else [])
    except Exception:
        if written:
            generated_storage.delete(written)
        raise
    log.info("document generated case_id=%s document_id=%s user=%s claude_text_used=%s", case_id, response.document_id, user,
             response.proofread)
    if fix.get("fixes") and response.proofread:
        response.template_fix_version = save_fix_version(session, fix["template_id"], fix["fixes"], fix["values"], user)
    return response


def list_generated_documents(session: Session, user: str, limit: int, offset: int):
    """Every petition this user has generated, for the 'Generated Petitions' screen. Names come from the case's own facts."""
    from app.petition.schemas.chat_schema import GeneratedDocumentItem, GeneratedDocumentList

    with session.begin():
        repo = CaseRepository(session)
        rows, total = repo.list_documents(user, limit, offset)
        chats = {c.case_id: c.id for c in repo.list_chats(user, 500)}
        items = []
        for document, case, template_name, variant_label in rows:
            values = cf.effective_fields(case.case_data or {})
            facts = (case.case_data or {}).get("facts") or {}
            items.append(GeneratedDocumentItem(
                document_id=document.id, case_id=case.id, chat_id=chats.get(case.id), petition_type=case.petition_type,
                template_name=template_name, variant_label=variant_label, template_version=document.template_version,
                language=case.language, status=document.status,
                petitioner_name=values.get("petitioner_name") or (facts.get("petitioner") or {}).get("full_name"),
                respondent_name=values.get("respondent_name") or (facts.get("respondent") or {}).get("full_name"),
                created_at=document.created_at))
        return GeneratedDocumentList(items=items, total=total)
