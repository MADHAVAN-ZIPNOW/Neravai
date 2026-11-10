"""Rules checked before a template is saved. Pure Python: no database and no network."""
import re
from typing import Callable

from app.petition.schemas.template_schema import DEFAULT_ITEM_SCHEMAS, CheckResult, TemplateDocument

PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
PHONE_FIELD = re.compile(r"phone|mobile|cell|contact_number")
PHONE_DIGITS = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PII_PATTERNS = {
    "phone number": PHONE_DIGITS,
    "Aadhaar-like number": re.compile(r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)"),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "email address": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "long digit run (bank or ID number)": re.compile(r"(?<!\d)\d{11,18}(?!\d)"),
}
SENSITIVE_GATE = "sensitive_allegations_approved"
CONDITIONAL_TYPES = ("conditional_section", "optional_clause")


def _duplicates(doc: TemplateDocument) -> list[str]:
    problems = []
    ids = [s.section_id for s in doc.document_structure]
    keys = [f.field_key for f in doc.template_fields]
    problems += [f"duplicate section_id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    problems += [f"duplicate field_key {k}" for k in sorted({k for k in keys if keys.count(k) > 1})]
    for s in doc.document_structure:
        problems += [f"duplicate placeholder {p} in {s.section_id}"
                     for p in sorted({p for p in s.placeholders if s.placeholders.count(p) > 1})]
    return problems


def _placeholders(doc: TemplateDocument) -> list[str]:
    keys = {f.field_key for f in doc.template_fields}
    problems = []
    for s in doc.document_structure:
        found = PLACEHOLDER.findall(s.cleaned_template_text)
        problems += [f"{s.section_id}: '{p}' is not snake_case" for p in found if not SNAKE.match(p)]
        problems += [f"{s.section_id}: placeholder {p} has no field" for p in sorted(set(found) - keys)]
        if set(found) != set(s.placeholders):
            problems.append(f"{s.section_id}: placeholders list does not match the text")
    return problems


def _required_rules(doc: TemplateDocument) -> list[str]:
    return [f"{f.field_key}: required field has no validation_rule"
            for f in doc.template_fields if f.is_required and not (f.validation_rule or "").strip()]


def _order(doc: TemplateDocument) -> list[str]:
    orders = [s.section_order for s in doc.document_structure]
    return [] if sorted(orders) == list(range(1, len(orders) + 1)) else ["section_order is not 1..n without gaps"]


def _conditions(doc: TemplateDocument) -> list[str]:
    ids = {s.section_id for s in doc.document_structure}
    keys = {f.field_key for f in doc.template_fields}
    problems = []
    for s in doc.document_structure:
        c = s.condition
        if s.section_type in CONDITIONAL_TYPES and not c.condition_key:
            problems.append(f"{s.section_id}: conditional section has no condition_key")
        if c.condition_key:
            if c.condition_key not in keys:
                problems.append(f"{s.section_id}: condition_key {c.condition_key} is not a field")
            if c.include_if_true not in ids or (c.include_if_false and c.include_if_false not in ids):
                problems.append(f"{s.section_id}: include_if_true / include_if_false point at unknown sections")
            if not any(r.include_section_id == s.section_id for r in doc.conditional_logic):
                problems.append(f"{s.section_id}: no conditional_logic rule includes this section")
    groups: dict[tuple, list] = {}
    for r in doc.conditional_logic:
        if r.condition_key not in keys:
            problems.append(f"rule {r.condition_key}: not a field")
        if r.include_section_id not in ids or (r.exclude_section_id and r.exclude_section_id not in ids):
            problems.append(f"rule {r.condition_key}={r.condition_value}: unknown section id")
        if r.include_section_id == r.exclude_section_id:
            problems.append(f"rule {r.condition_key}={r.condition_value}: includes and excludes {r.include_section_id}")
        groups.setdefault((r.condition_key, repr(r.condition_value)), []).append(r)
    for key, rules in groups.items():
        if {r.include_section_id for r in rules} & {r.exclude_section_id for r in rules}:
            problems.append(f"rule {key}: a section is included and excluded at the same time")
    return problems


def _ai_rules(doc: TemplateDocument) -> list[str]:
    keys = {f.field_key for f in doc.template_fields}
    types = {s.section_id: s.section_type for s in doc.document_structure}
    texts = {s.section_id: s.cleaned_template_text for s in doc.document_structure}
    problems = []
    for r in doc.ai_generated_sections:
        if types.get(r.section_id) != "ai_generated_section":
            problems.append(f"{r.section_id}: AI rule does not point at an ai_generated_section")
        if not r.required_inputs:
            problems.append(f"{r.section_id}: no required_inputs")
        problems += [f"{r.section_id}: input {i} is not a field" for i in r.required_inputs if i not in keys]
        if not r.must_not_include:
            problems.append(f"{r.section_id}: no must_not_include rules")
        inner = PLACEHOLDER.fullmatch(r.placeholder)
        if not inner or inner.group(1) not in keys:
            problems.append(f"{r.section_id}: placeholder {r.placeholder} is not a defined field")
        elif r.placeholder not in texts.get(r.section_id, ""):
            problems.append(f"{r.section_id}: placeholder {r.placeholder} is not in the section text")
    ruled = {r.section_id for r in doc.ai_generated_sections}
    problems += [f"{i}: AI section has no rule" for i, t in types.items() if t == "ai_generated_section" and i not in ruled]
    return problems


def _dependencies(doc: TemplateDocument) -> list[str]:
    keys = {f.field_key: f for f in doc.template_fields}
    problems = []
    for f in doc.template_fields:
        parent = f.depends_on.field_key
        if parent and parent not in keys:
            problems.append(f"{f.field_key}: depends_on unknown field {parent}")
        if parent and f.is_required:
            problems.append(f"{f.field_key}: dependent field must not be unconditionally required")
    return problems


def _pii_examples(doc: TemplateDocument) -> list[str]:
    problems = []
    for f in doc.template_fields:
        for label, pattern in PII_PATTERNS.items():
            if f.example_value and pattern.search(f.example_value):
                problems.append(f"{f.field_key}: example_value looks like a {label}")
    return problems


def _phone_not_rendered(doc: TemplateDocument) -> list[str]:
    problems = []
    for s in doc.document_structure:
        if s.section_type == "remove":
            continue
        problems += [f"{s.section_id}: renders {p}" for p in PLACEHOLDER.findall(s.cleaned_template_text)
                     if PHONE_FIELD.search(p)]
        if PHONE_DIGITS.search(s.cleaned_template_text):
            problems.append(f"{s.section_id}: contains a phone number")
    return problems


def _sensitive_control(doc: TemplateDocument) -> list[str]:
    fields = {f.field_key: f for f in doc.template_fields}
    gated = [f for f in doc.template_fields if f.field_key.startswith("sensitive_allegations")]
    if not gated:
        return []
    gate = fields.get(SENSITIVE_GATE)
    problems = []
    if gate is None or gate.field_type != "boolean" or not gate.is_required:
        problems.append(f"{SENSITIVE_GATE} must exist as a required boolean field")
    approval = {r.section_id: r.requires_lawyer_approval for r in doc.ai_generated_sections}
    sections = [s for s in doc.document_structure if s.condition.condition_key == SENSITIVE_GATE]
    if not sections:
        problems.append("no section is gated by " + SENSITIVE_GATE)
    for s in sections:
        if not s.condition.include_if_false:
            problems.append(f"{s.section_id}: gated section has no include_if_false")
        if not approval.get(s.section_id):
            problems.append(f"{s.section_id}: gated AI section does not require lawyer approval")
    problems += [f"{f.field_key}: must depend on {SENSITIVE_GATE}" for f in gated
                 if f.field_key != SENSITIVE_GATE and f.depends_on.field_key != SENSITIVE_GATE]
    return problems


def _upload_status(doc: TemplateDocument) -> list[str]:
    return ["a template cannot be uploaded as approved; approval is a separate lawyer action"] \
        if doc.template_metadata.status == "approved" else []


def _array_schemas(doc: TemplateDocument) -> list[str]:
    return [f"{f.field_key}: array field has no item_schema" for f in doc.template_fields
            if f.field_type == "json_array" and not f.item_schema and f.field_key not in DEFAULT_ITEM_SCHEMAS]


CHECKS: list[tuple[str, Callable[[TemplateDocument], list[str]]]] = [
    ("no duplicate section_id, field_key or placeholder", _duplicates),
    ("every placeholder is snake_case and defined in template_fields", _placeholders),
    ("every required field has a validation rule", _required_rules),
    ("section order is sequential", _order),
    ("every conditional section and rule is valid and never includes and excludes the same section", _conditions),
    ("every AI section has inputs and must-not-include rules", _ai_rules),
    ("field dependencies are valid", _dependencies),
    ("no real PII in example values", _pii_examples),
    ("no advocate phone number rendered in the petition", _phone_not_rendered),
    ("sensitive allegations need explicit lawyer approval", _sensitive_control),
    ("template is not uploaded as approved", _upload_status),
    ("array fields have an item schema", _array_schemas),
]


def run_checks(doc: TemplateDocument) -> list[CheckResult]:
    results = []
    for name, check in CHECKS:
        problems = check(doc)
        results.append(CheckResult(check_name=name, status="fail" if problems else "pass",
                                   details="; ".join(problems[:10]) if problems else None))
    return results
