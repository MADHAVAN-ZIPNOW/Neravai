"""A lawyer's hand edits to one section of a build before saving. An edit may only use placeholders the template already
has, and may not bring a date, phone, ID or address back in: the same promise the builder itself keeps."""
import uuid
import copy
from sqlalchemy.orm import Session

from app.petition.builder.detect import find_structured
from app.petition.builder.textutil import PLACEHOLDER, strip_placeholders
from app.petition.db.build_repository import BuildRepository
from app.petition.services.build_service import BuildError, get_owned

EDITS_KEY = "section_edits"
MAX_SECTION_CHARS = 20000


def check_edit(text: str, allowed: set[str]) -> str:
    """Return the cleaned text, or raise BuildError(422) saying why it is refused."""
    text = text.strip()
    if not text:
        raise BuildError(422, "The section text cannot be empty")
    if len(text) > MAX_SECTION_CHARS:
        raise BuildError(422, "The section text is too long")
    unknown = sorted(set(PLACEHOLDER.findall(text)) - allowed)
    if unknown:
        raise BuildError(422, "Unknown placeholder: " + ", ".join(unknown))
    left = find_structured(strip_placeholders(text))
    if left:
        kinds = ", ".join(sorted({f.kind for f in left}))
        raise BuildError(422, f"A client detail is still in the text ({kinds}); use a placeholder instead")
    return text


def apply_edits(draft: dict, edits: dict) -> dict:
    """The draft with the lawyer's edited text in place; placeholders recomputed."""
    out = copy.deepcopy(draft)
    for section in out.get("document_structure", []):
        new = edits.get(section["section_id"])
        if new is not None:
            section["cleaned_template_text"] = new
            section["placeholders"] = list(dict.fromkeys(PLACEHOLDER.findall(new)))
    return out


def _editable(session: Session, user: str, build_id: uuid.UUID, is_admin: bool):
    row = get_owned(session, user, build_id, is_admin)
    if row.status != "ready_for_review":
        raise BuildError(409, "Only a build that is ready for review can be changed")
    return row


def edit_section(session: Session, user: str, build_id: uuid.UUID, is_admin: bool, section_id: str, text: str) -> None:
    with session.begin():
        row = _editable(session, user, build_id, is_admin)
        sections = (row.draft_json or {}).get("document_structure", [])
        if section_id not in {s["section_id"] for s in sections}:
            raise BuildError(404, "Section not found")
        allowed = {f["field_key"] for f in row.draft_json.get("template_fields", [])}
        clean = check_edit(text, allowed)
        decisions = dict(row.decisions or {})
        decisions[EDITS_KEY] = {**decisions.get(EDITS_KEY, {}), section_id: clean}
        BuildRepository(session).set_decisions(build_id, decisions)


def revert_section(session: Session, user: str, build_id: uuid.UUID, is_admin: bool, section_id: str) -> None:
    with session.begin():
        row = _editable(session, user, build_id, is_admin)
        decisions = dict(row.decisions or {})
        edits = dict(decisions.get(EDITS_KEY, {}))
        edits.pop(section_id, None)
        decisions[EDITS_KEY] = edits
        BuildRepository(session).set_decisions(build_id, decisions)
