"""Applies Claude's finished template (claude_review.Review) to the build, and the checks that guard it."""
import re
from dataclasses import replace
from typing import Optional

from app.petition.builder.claude_review import KEY, Review, facts_left, variables_in
from app.petition.builder.identify import Identity
from app.petition.builder.model import Flag, TemplateSegment
from app.petition.builder.registry import Registry
from app.petition.builder.verify import Check
from app.petition.builder.vocabulary import GROUNDS_INPUT, GROUNDS_SECTION, KNOWN, VariableSpec

EXAMPLES = {"text": "Sample", "date": "2024-01-15", "number": "35", "boolean": "true", "address": "1 Example Street, Example City",
            "rich_text": "Sample text"}
STORY_VARIABLES = ("facts_paragraph", "grounds_section")
NEVER_PRINTED = re.compile(r"[^\S\n]*(?:(?:ph(?:one)?|mobile|cell|email|e-mail|aadhaar|pan)\.?\s*(?:no\.?|number)?\s*[:.-]?\s*)?"
                           r"\{\{\s*[a-z0-9_]*(?:phone|mobile|cell|contact_number|email|aadhaar|pan_number)[a-z0-9_]*\s*\}\}", re.I)
FACTS_PARAGRAPH = VariableSpec("facts_paragraph", "Facts of the case (written from the lawyer's facts)", "ai_generated", True,
                               "generated only from grounds_facts_input; lawyer must approve before use", "")


def _spec(key: str, declared: dict[str, dict], registry: Registry) -> VariableSpec:
    if key == "grounds_section":
        return GROUNDS_SECTION
    if key == "facts_paragraph":
        return FACTS_PARAGRAPH
    if key in registry.specs:
        return registry.specs[key]
    if key in KNOWN:
        return KNOWN[key]
    found = declared.get(key) or {}
    field_type = found.get("field_type") if found.get("field_type") in EXAMPLES else "text"
    label = str(found.get("label") or key.replace("_", " ").capitalize())[:120]
    return VariableSpec(key, label, field_type, bool(found.get("sensitive", True)), "non-empty", EXAMPLES[field_type])


def apply(sections: list[TemplateSegment], registry: Registry, identity: Identity, review: Review) -> tuple[list[TemplateSegment], Identity, list[Flag]]:
    """Claude's sections replace the rules draft; variables get specs; a confident petition type replaces an unsure one."""
    old = {s.section_id: s for s in sections}
    story = {s.section_id: s for s in sections if set(s.variables) & set(STORY_VARIABLES) and s.section_type == "ai_generated_section"}
    finished: list[TemplateSegment] = []
    for index, raw in enumerate(review.sections, 1):
        section_id = raw["section_id"] if KEY.match(str(raw.get("section_id", ""))) else f"section_{index}"
        if any(s.section_id == section_id for s in finished):
            section_id = f"{section_id}_{index}"
        text = NEVER_PRINTED.sub("", str(raw["text"])).strip()  # phones, emails and ID numbers are removed, never templated
        section_type = raw.get("section_type") or "variable_text"
        names = variables_in(text)
        if section_type == "ai_generated_section" and len(names) != 1:
            section_type = "variable_text" if names else "fixed_legal_text"  # an AI section is exactly one variable, nothing else
        if section_type in ("conditional_section", "optional_clause"):  # Claude gives no condition, and one without it is invalid
            section_type = "variable_text" if names else "fixed_legal_text"
        if section_type == "fixed_legal_text" and names:
            section_type = "variable_text"
        before = old.get(section_id)
        finished.append(TemplateSegment(section_id, str(raw.get("name") or section_id)[:120], section_type, text,
                                        before.original_masked if before else "", names,
                                        before.required if before else True, 0.9))
    for kept in story.values():  # the rules' story sections stay if Claude dropped them
        if not any(set(kept.variables) & set(s.variables) for s in finished):
            finished.append(kept)
    used = {v for s in finished for v in s.variables}
    declared = {v["key"]: v for v in review.variables if KEY.match(str(v.get("key", "")))}
    for key in sorted(used):
        registry.specs[key] = _spec(key, declared, registry)
    registry.specs.setdefault("grounds_facts_input", GROUNDS_INPUT)  # the chat collects the facts the AI sections are written from
    registry.specs.setdefault("grounds_section", GROUNDS_SECTION)
    flags = [Flag("info", "claude_note", note) for note in review.notes]
    if review.type_confidence >= 0.6 and KEY.match(review.petition_type) and (
            identity.petition_type_confidence < review.type_confidence or identity.petition_type == "other_petition"):
        identity = replace(identity, petition_type=review.petition_type, petition_type_confidence=round(review.type_confidence, 2),
                           court=review.court[:60] or identity.court, language=review.language or identity.language,
                           notes=[n for n in identity.notes if "not recognised" not in n])
    return finished, identity, flags


def check_claude_facts(sections: list[TemplateSegment], review: Optional[Review], registry: Registry) -> Check:
    """Every fact Claude removed, every fact its audit still saw, and every fact the rules found must be absent from the text."""
    name = "no fact found by Claude or the rules is left"
    if review is None:
        return Check(name, "pass", "Claude review not used")
    text = "\n".join(s.text for s in sections)
    left = facts_left(text, review.removed_facts + review.leftovers + [f.value for f in registry.facts])
    if "(audit unavailable)" in review.leftovers:
        return Check(name, "warn", "The independent Claude audit could not run; read the template carefully.")
    return Check(name, "fail", f"{len(left)} case fact(s) still in the text") if left else Check(name, "pass")


def facts_still_left(sections: list[TemplateSegment], review: Optional[Review], registry: Registry) -> list[str]:
    """The facts (from Claude's list, its audit and the rules) still written in the template: what a repair must remove."""
    if review is None:
        return []
    text = "\n".join(s.text for s in sections)
    found = review.removed_facts + [f for f in review.leftovers if f != "(audit unavailable)"] + [f.value for f in registry.facts]
    return facts_left(text, found)
