"""Claude drafts a petition's free-text sections (grounds, facts) from what the lawyer gave in the chat, in the template's language.

Facts come only from the lawyer: the lawyer's grounds/incident text and the case's filled fields. Claude decides the wording and the
paragraphs. A guard drops the draft if it contains a date or number that the lawyer never gave (an invented fact), and the renderer
then falls back to the lawyer's own text. Sensitive allegations are never drafted here (they need the lawyer's own approved text).
"""
import re
from typing import Optional

from app.core.claude_subscription import RunQuery
from app.petition.db.template_definition_repository import TemplateDefinition
from app.petition.services import case_facts as cf
from app.petition.services import claude_writer

DRAFTED = {  # section -> what to write
    "grounds_section": "the GROUNDS of the petition: numbered-style legal grounds (one per paragraph) explaining why the court should "
                       "grant the relief, written from the lawyer's facts",
    "facts_paragraph": "the FACTS of the case: a clear narrative of what happened, in order, one paragraph per stage",
}
SOURCE_KEY = "grounds_facts_input"
NUMBERS = re.compile(r"\d+")
SCHEMA = {"type": "object", "properties": {"paragraphs": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 20}},
          "required": ["paragraphs"], "additionalProperties": False}
SYSTEM = ("You are an experienced Indian advocate drafting a petition for a court in Tamil Nadu. Write in the petition's language, in "
          "formal court style. Use ONLY the facts the lawyer gave (the case details and the lawyer's notes): never add a name, date, "
          "amount, place, section number or event that is not in them. State every specific act or incident in the lawyer's notes "
          "concretely (do not soften them into general words), and do not repeat what the rest of the petition already says. Return "
          "each paragraph as a separate item, without paragraph numbers (the document numbers them).")


def _surrounding(definition: TemplateDefinition, section_id: str) -> str:
    return "\n".join(f"[{s.section_id}] {s.text}" for s in definition.sections if s.section_id != section_id)[:5000]


def _case_details(values: dict) -> str:
    lines = [f"- {key}: {value}" for key, value in values.items()
             if key != SOURCE_KEY and not cf.is_blank(value) and not isinstance(value, (list, dict))
             and not key.endswith(("_input", "_approved"))]  # approval switches are app settings, not case facts
    return "\n".join(lines)[:4000]


def _invented_numbers(paragraphs: list[str], given: str) -> set[str]:
    allowed = set(NUMBERS.findall(given))
    return {n for p in paragraphs for n in NUMBERS.findall(p) if n not in allowed}


def draft_sections(definition: TemplateDefinition, values: dict, run_query: Optional[RunQuery] = None) -> dict[str, list[str]]:
    """section_id -> paragraphs, for each free-text section the lawyer did not write themselves. Empty when Claude is off or fails."""
    notes = values.get(SOURCE_KEY)
    if cf.is_blank(notes):
        return {}
    drafts: dict[str, list[str]] = {}
    details = _case_details(values)
    for section_id in sorted(definition.ai_section_ids):
        if section_id not in DRAFTED or not cf.is_blank(values.get(section_id)):
            continue
        prompt = (f"Petition language: {definition.language}\nWrite {DRAFTED[section_id]}.\n\nCase details:\n{details}\n\n"
                  f"Lawyer's notes:\n{notes}\n\nThe rest of the petition (placeholders in {{{{ }}}} are filled separately):\n"
                  f"{_surrounding(definition, section_id)}")
        answer = claude_writer.ask_json(SYSTEM, prompt, SCHEMA, run_query=run_query)
        paragraphs = [str(p).strip() for p in (answer or {}).get("paragraphs", []) if str(p).strip()]
        if paragraphs and not _invented_numbers(paragraphs, f"{details}\n{notes}\n{_surrounding(definition, section_id)}"):
            drafts[section_id] = paragraphs
    return drafts
