"""Mistakes Claude finds in a stored template's own wording while it writes a petition become a NEW DRAFT VERSION of that template
(owner request 2026-11-22), so they are fixed at the source instead of again in every petition.

Claude reports, per section, the corrected TEMPLATE text (blanks kept, no case facts) and why. Code accepts a fix only if it keeps
exactly the same {{blanks}}, brings in no number the section did not have, contains none of this case's names, places or dates,
and stays a correction (length between half and nearly double). Accepted fixes are saved through the normal template service as
the next version (1.2 -> 1.3), status draft, with the same Word layout. An approved version is never changed; no new draft is made
while a newer version of the template already exists (one fix draft waits for the admin at a time). An admin approves it like any
template. Never fails the petition: any problem is logged by type only and the petition is delivered as usual.
"""
import uuid
import copy
import logging
import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.petition.db.template_models import Template
from app.petition.schemas.template_schema import TemplateDocument
from app.petition.services import case_facts as cf
from app.petition.services import template_service
from app.petition.services.local_template_storage import LocalTemplateStorage

log = logging.getLogger("app.template_fixes")
PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}")
NUMBERS = re.compile(r"\d+")


def _case_strings(values: dict) -> list[str]:
    """This case's own words (names, places, dates...) that must never enter a template."""
    out = []
    for value in values.values():
        if isinstance(value, str) and len(value.strip()) >= 3 and not cf.is_blank(value):
            out += [part.strip() for part in re.split(r"[,\n]", value) if len(part.strip()) >= 3]
    return out


def accepted(old: str, new: str, values: dict) -> bool:
    if not new.strip() or new.strip() == old.strip():
        return False
    if set(PLACEHOLDER.findall(new)) != set(PLACEHOLDER.findall(old)):
        return False  # a blank added or lost: a template change for a person, not a typo fix
    if not set(NUMBERS.findall(PLACEHOLDER.sub(" ", new))) <= set(NUMBERS.findall(PLACEHOLDER.sub(" ", old))):
        return False
    if any(s in new and s not in old for s in _case_strings(values)):
        return False  # a client's fact would enter the template
    return 0.5 * len(old) <= len(new) <= 1.9 * len(old) + 40


def _next_version(version: str, taken: set[str]) -> str:
    major, _, minor = version.partition(".")
    number = int(minor or 0) + 1
    while f"{major}.{number}" in taken:
        number += 1
    return f"{major}.{number}"


def save_fix_version(session: Session, template_id: uuid.UUID, fixes: list[dict], values: dict, actor: str,
                     storage: Optional[LocalTemplateStorage] = None) -> Optional[str]:
    """The new draft version ("1.3") or None (no acceptable fix, a newer version already waiting, or any error)."""
    try:
        with session.begin():
            row = session.get(Template, template_id)
            if row is None or not row.raw_template_json:
                return None
            versions = set(session.execute(select(Template.version).where(Template.template_name == row.template_name)).scalars())
            if any(_newer(v, row.version) for v in versions):
                return None  # a fix or a newer version is already waiting for the admin
            raw = copy.deepcopy(row.raw_template_json)
            file_path, base_version = row.file_path, row.version
        sections = {s.get("section_id"): s for s in raw.get("document_structure", [])}
        changed = 0
        for fix in fixes:
            section = sections.get(str(fix.get("section_id")))
            new = str(fix.get("template_text", ""))
            if section is not None and accepted(section.get("cleaned_template_text", ""), new, values):
                section["cleaned_template_text"] = new.strip()
                changed += 1
        if not changed:
            return None
        version = _next_version(base_version, versions)
        raw["template_metadata"]["version"], raw["template_metadata"]["status"] = version, "draft"
        storage = storage or LocalTemplateStorage()
        docx = storage.get_template_file_path(template_id, lambda _id: file_path).read_bytes()
        template_service.save_template(session, TemplateDocument.model_validate(raw), raw, docx, actor, allow_update=False,
                                       storage=storage)
        log.info("template fix saved template_id=%s new_version=%s sections=%d", template_id, version, changed)
        return version
    except Exception as error:  # noqa: BLE001 - a template fix must never cost the lawyer the petition
        log.warning("template fix not saved template_id=%s error=%s", template_id, type(error).__name__)
        return None


def _newer(version: str, than: str) -> bool:
    def key(v: str) -> tuple[int, ...]:
        return tuple(int(p) if p.isdigit() else 0 for p in v.split("."))
    return key(version) > key(than)
