"""Case facts: merging what the model extracts, mapping it onto template fields, and checking what is missing.
Pure functions. Nothing here logs anything: the data is client information."""
import copy
import re
from datetime import date
from typing import Any, Optional

from app.petition.db.template_definition_repository import FieldDef
from app.petition.schemas.case_facts_schema import BLANK_WORDS, ExtractedFacts

PARTY_FIELDS = {
    "petitioner_name": ("petitioner", "full_name"), "petitioner_age": ("petitioner", "age"),
    "petitioner_address": ("petitioner", "address"), "respondent_name": ("respondent", "full_name"),
    "respondent_age": ("respondent", "age"), "respondent_address": ("respondent", "address"),
    "marriage_date": ("marriage", "date"), "marriage_place": ("marriage", "place"),
}
GENDERS = {"male": "male", "m": "male", "boy": "male", "son": "male", "ஆண்": "male",
           "female": "female", "f": "female", "girl": "female", "daughter": "female", "பெண்": "female"}
ENUM_RULE = re.compile(r"([a-z_]+(?: \| [a-z_]+)+)")


def empty_facts() -> dict:
    return {"petition_type": None, "jurisdiction": None, "language": None, "petitioner": {}, "respondent": {}, "separation_date": None,
            "marriage": {}, "children": [], "grounds": [], "reliefs_sought": [], "grounds_facts_input": None}


def normalize_gender(value: Optional[str]) -> Optional[str]:
    return GENDERS.get((value or "").strip().lower())


def is_blank(value: Any) -> bool:
    if isinstance(value, str) and value.strip().lower() in BLANK_WORDS:
        return True
    return value is None or (isinstance(value, str) and not value.strip()) or (isinstance(value, list) and not value)


def _same_child(a: dict, b: dict) -> bool:
    name_a, name_b = (a.get("name") or "").strip().lower(), (b.get("name") or "").strip().lower()
    return bool(name_a and name_a == name_b) or bool(a.get("date_of_birth") and a.get("date_of_birth") == b.get("date_of_birth"))


def merge_facts(existing: dict, new: ExtractedFacts) -> dict:
    """New facts are added to the old ones. A missing value never erases a known one."""
    merged = copy.deepcopy(existing) if existing else empty_facts()
    for key in ("petition_type", "jurisdiction", "language"):
        if getattr(new, key):
            merged[key] = getattr(new, key)
    if new.separation_date:
        merged["separation_date"] = new.separation_date
    for part in ("petitioner", "respondent", "marriage"):
        target = merged.setdefault(part, {})
        target.update({k: v for k, v in getattr(new, part).model_dump().items() if not is_blank(v)})
    children = merged.setdefault("children", [])
    for child in (c.model_dump() for c in new.children):
        if all(is_blank(v) for v in child.values()):
            continue
        match = next((c for c in children if _same_child(c, child)), None)
        if match is None:
            children.append({k: v for k, v in child.items() if not is_blank(v)})
        else:
            match.update({k: v for k, v in child.items() if not is_blank(v)
                          and not (k == "name" and str(match.get("name") or "").strip().lower() == str(v).strip().lower())})
    for key, items in (("grounds", new.grounds), ("reliefs_sought", new.reliefs_sought)):
        known = {x.strip().lower() for x in merged.setdefault(key, [])}
        merged[key] += [x.strip() for x in items if x.strip() and x.strip().lower() not in known]
    text = (new.grounds_facts_input or "").strip()
    if text and text not in (merged.get("grounds_facts_input") or ""):
        merged["grounds_facts_input"] = "\n".join(p for p in (merged.get("grounds_facts_input"), text) if p)
    return merged


def facts_to_fields(facts: dict) -> dict:
    """The facts, under the names the template uses. has_children is true when a child was mentioned."""
    out: dict = {}
    for field, (part, key) in PARTY_FIELDS.items():
        value = (facts.get(part) or {}).get(key)
        if not is_blank(value):
            out[field] = value
    children = [c for c in facts.get("children") or [] if not all(is_blank(v) for v in c.values())]
    if children:
        out["children"], out["has_children"] = children, True
    if not is_blank(facts.get("separation_date")):
        out["separation_date"] = facts["separation_date"]
    if not is_blank(facts.get("grounds_facts_input")):
        out["grounds_facts_input"] = facts["grounds_facts_input"]
    return out


def effective_fields(case_data: dict) -> dict:
    """What the template sees: extracted facts, then the lawyer's edits on top."""
    return {**facts_to_fields(case_data.get("facts") or {}), **(case_data.get("fields") or {})}


def children_complete(children: Any) -> bool:
    return isinstance(children, list) and bool(children) and all(
        isinstance(c, dict) and not is_blank(c.get("name")) and not is_blank(c.get("date_of_birth"))
        and normalize_gender(c.get("gender")) for c in children)


def documents_complete(documents: Any) -> bool:
    return isinstance(documents, list) and bool(documents) and all(
        isinstance(d, dict) and not is_blank(d.get("document_name")) and d.get("document_type") for d in documents)


def field_missing(definition: FieldDef, value: Any) -> bool:
    if definition.key == "children":
        return not children_complete(value)
    if definition.key == "documents":
        return not documents_complete(value)
    return is_blank(value)  # False and 0 are real answers, not missing


def required_keys(definitions: list[FieldDef], values: dict) -> list[str]:
    """is_required fields, plus a dependent field when its parent condition is true (dowry_details needs
    has_dowry_details = true, children needs has_children = true). AI-drafted fields are never asked for."""
    needed = []
    for definition in definitions:
        if definition.type == "ai_generated":
            continue
        if definition.depends_on_key:
            if values.get(definition.depends_on_key) == definition.depends_on_value:
                needed.append(definition.key)
        elif definition.required:
            needed.append(definition.key)
    return needed


def missing_keys(definitions: list[FieldDef], values: dict) -> list[str]:
    by_key = {d.key: d for d in definitions}
    return [k for k in required_keys(definitions, values) if field_missing(by_key[k], values.get(k))]


def parse_iso(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def validate_dates(values: dict, today: Optional[date] = None) -> list[str]:
    """Date rules from the template: marriage in the past, separation after marriage and not after signing,
    signing today or later, every child born after the marriage and not in the future."""
    today = today or date.today()
    problems: list[str] = []
    dates = {k: parse_iso(values.get(k)) for k in ("marriage_date", "separation_date", "signing_date")}
    for key, parsed in dates.items():
        if values.get(key) and parsed is None:
            problems.append(f"{key} is not a valid date")
    marriage, separation, signing = dates["marriage_date"], dates["separation_date"], dates["signing_date"]
    if marriage and marriage >= today:
        problems.append("marriage_date must be in the past")
    if marriage and separation and separation <= marriage:
        problems.append("separation_date must be after marriage_date")
    if separation and signing and separation > signing:
        problems.append("separation_date must not be after signing_date")
    if signing and signing < today:
        problems.append("signing_date must be today or later")
    for number, child in enumerate(values.get("children") or [], 1):
        born = parse_iso((child or {}).get("date_of_birth"))
        if born and (born > today or (marriage and born <= marriage)):
            problems.append(f"child {number}: date_of_birth must be after marriage_date and not in the future")
    return problems


def enum_values(definition: FieldDef) -> list[str]:
    match = ENUM_RULE.search(definition.rule)
    return [v.strip() for v in match.group(1).split("|")] if match else []
