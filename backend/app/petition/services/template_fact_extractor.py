"""Reads the facts a lawyer types into the fields of ANY template, not only the divorce one. The chat asks for what the
chosen template is still missing; this module turns the typed text into those fields.

Two steps, cheapest first: (1) lines written as 'Label: value' are matched to the template's own field labels by rules;
(2) for the rest, the local model is asked for exactly the missing fields and nothing else. Every answer is checked: it is
coerced to the field's type, and text values must really appear in what the lawyer wrote, so nothing is invented."""
import re
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.petition.db.template_definition_repository import FieldDef, TemplateDefinition
from app.petition.services import case_facts as cf
from app.petition.services.field_values import InvalidValue, coerce_value
from app.petition.services.petition_llm_client import PetitionLlmClient

MAX_TEXT_CHARS = 6000  # the whole conversation of the lawyer, newest last
MAX_FIELDS_PER_ASK = 14  # a CPU-only PC answers a long list slowly; the rest are asked on the next message
MAX_FIELDS_PER_ASK_CLAUDE = 40  # Claude reads every missing field in one go
DIVORCE_KEYS = {"petitioner_name", "respondent_name", "marriage_date"}
SKIP_TYPES = ("ai_generated", "json_array")
LABELLED_LINE = re.compile(r"^\s*(?P<label>[^:\n]{2,60}?)\s*[:：]\s*(?P<value>\S.*)$")
WORDS = re.compile(r"[\w஀-௿]+", re.UNICODE)
GROUNDING_SHARE = 0.6  # a text answer is kept only if this share of its words appears in the lawyer's own text

PROMPT = ("You read what a lawyer typed about a court case. Fill ONLY the fields listed below, using ONLY facts the lawyer "
          "stated. Leave a field out if it is not stated. Never guess. Copy names and places in the original script "
          "(Tamil stays Tamil). Dates as YYYY-MM-DD. Numbers as digits only. true/false for yes/no fields.\n"
          "Return JSON only, in this shape: {\"fields\": {\"<key>\": <value>}}\n\nFIELDS:\n{fields}\n\nTEXT:\n{text}")


class FieldAnswers(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)


def is_divorce_vocabulary(keys: set[str]) -> bool:
    """The hand-made divorce template (and divorce templates built from the same names) keeps the original chat flow."""
    return DIVORCE_KEYS <= keys


def uses_generic_flow(definition: Optional[TemplateDefinition]) -> bool:
    return definition is not None and not is_divorce_vocabulary({f.key for f in definition.fields})


def askable_fields(definition: TemplateDefinition, values: dict) -> list[FieldDef]:
    """The template's missing fields that can be typed as text, in the template's own order."""
    missing = set(cf.missing_keys(definition.fields, values))
    return [f for f in definition.fields if f.key in missing and f.type not in SKIP_TYPES]


def _norm(text: str) -> str:
    return " ".join(WORDS.findall(text.casefold()))


def _typed(field: FieldDef, raw: Any) -> Any:
    """The value cleaned to the field's type, or None if it does not fit."""
    if field.type == "number" and isinstance(raw, str):
        digits = re.sub(r"[^\d.]", "", raw)
        raw = (float(digits) if "." in digits else int(digits)) if digits else raw
    if field.type == "boolean" and isinstance(raw, str):
        raw = {"true": True, "yes": True, "false": False, "no": False, "ஆம்": True, "இல்லை": False}.get(raw.strip().lower(), raw)
    try:
        return coerce_value(field, raw)
    except (InvalidValue, ValueError):
        return None


def parse_labelled_lines(text: str, fields: list[FieldDef]) -> dict[str, Any]:
    """'Accused name: Ramesh' fills the field whose label (or key) is 'accused name'. Rules only, instant."""
    by_label = {_norm(f.label): f for f in fields} | {_norm(f.key.replace("_", " ")): f for f in fields}
    found: dict[str, Any] = {}
    for line in text.splitlines():
        match = LABELLED_LINE.match(line)
        field = by_label.get(_norm(match.group("label"))) if match else None
        if field is not None:
            value = _typed(field, match.group("value").strip())
            if value is not None:
                found[field.key] = value
    return found


def _grounded(field: FieldDef, value: Any, text: str) -> bool:
    """Text answers must come from the lawyer's own words; dates and numbers are checked by their type."""
    if field.type not in ("text", "address", "rich_text", "enum"):
        return True
    words = _norm(str(value)).split()
    source = set(_norm(text).split())
    return bool(words) and sum(w in source or any(w.startswith(s[:4]) for s in source if len(s) >= 4) for w in words) \
        >= GROUNDING_SHARE * len(words)


def _field_line(field: FieldDef) -> str:
    hint = {"date": "date YYYY-MM-DD", "number": "number", "boolean": "true or false", "address": "address", "enum": "one of: " + ", ".join(cf.enum_values(field))}
    return f"- {field.key}: {field.label} ({hint.get(field.type, 'text')})"


def extract_fields(client: PetitionLlmClient, fields: list[FieldDef], text: str) -> dict[str, Any]:
    """Asks the local model for the missing fields only. May raise PetitionLlmError; the caller keeps the message anyway."""
    asked = fields[:MAX_FIELDS_PER_ASK_CLAUDE if getattr(client, "is_claude", False) else MAX_FIELDS_PER_ASK]
    prompt = PROMPT.replace("{fields}", "\n".join(_field_line(f) for f in asked)).replace("{text}", text[:MAX_TEXT_CHARS])
    answers = client.ask_json(prompt, FieldAnswers).fields
    found: dict[str, Any] = {}
    for field in asked:
        raw = answers.get(field.key)
        if cf.is_blank(raw) and not isinstance(raw, bool):
            continue
        value = _typed(field, raw)
        if value is not None and _grounded(field, value, text):
            found[field.key] = value
    return found
