"""Template updates waiting for an admin: a draft version newer than an approved version of the same template (for example the
corrected version Claude saves while writing petitions, services/template_fixes.py), with the sections that changed. Template
text only: templates hold no client facts."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.petition.db.template_models import Template


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) if part.isdigit() else 0 for part in version.split("."))


def _sections(row: Template) -> dict[str, tuple[str, str]]:
    return {s["section_id"]: (s.get("section_name") or s["section_id"], s.get("cleaned_template_text", ""))
            for s in (row.raw_template_json or {}).get("document_structure", [])}


def waiting_updates(session: Session) -> list[dict]:
    """One entry per draft version that follows an approved one, newest first, with its changed sections."""
    with session.begin():
        rows = list(session.execute(select(Template)).scalars())
    by_name: dict[str, list[Template]] = {}
    for row in rows:
        by_name.setdefault(row.template_name, []).append(row)
    updates = []
    for name, versions in by_name.items():
        versions.sort(key=lambda r: _key(r.version))
        approved = [r for r in versions if r.status == "approved"]
        if not approved:
            continue
        base = approved[-1]
        for draft in (r for r in versions if r.status != "approved" and _key(r.version) > _key(base.version)):
            old, new = _sections(base), _sections(draft)
            changes = [{"section_id": sid, "section_name": new[sid][0], "before": old.get(sid, ("", ""))[1], "after": new[sid][1]}
                       for sid in new if new[sid][1] != old.get(sid, ("", ""))[1]]
            if changes:
                updates.append({"template_id": draft.id, "template_name": name, "label": draft.variant_label or name,
                                "version": draft.version, "base_version": base.version, "changes": changes})
    return sorted(updates, key=lambda u: (u["template_name"], _key(u["version"])), reverse=True)
