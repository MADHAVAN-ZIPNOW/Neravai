"""Writes the finished template as JSON in the same shape as the hand-made divorce template (v1.2), so the existing
validator, uploader and renderer accept it unchanged. Contains no client facts: originals are stored masked."""
import re
from dataclasses import dataclass

from app.petition.builder.grounds import drafting_hint
from app.petition.builder.model import Flag, RemovedFact, TemplateSegment
from app.petition.builder.registry import Registry

OPTIONAL_FIELDS = ("case_number", "case_year", "ground_types")
GROUNDS_RULE = {
    "section_id": "grounds_section", "section_name": "Facts and grounds", "placeholder": "{{grounds_section}}",
    "required_inputs": ["grounds_facts_input"], "approved_clause_types": [],
    "drafting_instructions": "Write numbered paragraphs continuing after the clauses above, in the language and register of "
                             "the lawyer's own text, in the order of events. One event or allegation per paragraph.",
    "must_not_include": ["any date, amount, place, name, incident or allegation not present in grounds_facts_input",
                         "case-law citations", "legal advice or opinions on the chance of success",
                         "reliefs other than those in the prayer section"],
    "validation_rules": ["If a fact needed is missing or unclear, return needs_information with no draft text.",
                         "Every date, amount, place, name and allegation in the output must be traceable to grounds_facts_input."],
    "requires_lawyer_approval": True}


@dataclass
class Meta:
    template_name: str
    petition_type: str
    jurisdiction: str
    language: str  # 'Tamil' or 'English'
    version: str
    source_id: str  # the build number, never the file name
    review_questions: list[str]


GENERIC_PREFIXES = ("person_name_", "event_date_", "amount_", "address_", "reference_number_", "place_", "age_")


def _context_label(key: str, segments: list[TemplateSegment], base: str) -> str:
    """A numbered variable is named from the words just before it in the petition ('FIR No. ...' becomes 'FIR No (Reference
    number 1)'), so the chat can ask the lawyer for it in plain words."""
    pattern = re.compile(r"((?:\S+\s+){1,2})" + re.escape("{{" + key + "}}"))
    for segment in segments:
        match = pattern.search(segment.text)
        if match:
            words = [w for w in match.group(1).split() if "{{" not in w and "}}" not in w]
            phrase = " ".join(words).strip(" :-,.()[]/")
            if len(phrase) >= 3:
                return f"{phrase[-40:]} ({base})"
    return base


def _fields(segments: list[TemplateSegment], registry: Registry) -> list[dict]:
    used = list(dict.fromkeys(v for s in segments for v in s.variables))
    extra = ["grounds_facts_input", "grounds_section"] + (["ground_types"] if "ground_types" in registry.specs else [])
    keys = used + [k for k in extra if k not in used]
    out = []
    for key in keys:
        spec = registry.specs[key]
        required = key not in OPTIONAL_FIELDS and spec.field_type != "ai_generated"
        label = _context_label(key, segments, spec.label) if key.startswith(GENERIC_PREFIXES) else spec.label
        out.append({"field_key": key, "field_label": label, "field_type": spec.field_type, "is_required": required,
                    "validation_rule": spec.rule, "example_value": spec.example or None, "source": "lawyer input",
                    "sensitive": spec.sensitive, "depends_on": {"field_key": None, "operator": None, "value": None}})
    return out


def _sections(segments: list[TemplateSegment]) -> list[dict]:
    return [{"section_id": s.section_id, "section_name": s.name, "section_order": i, "section_type": s.section_type,
             "original_text": s.original_masked, "cleaned_template_text": s.text, "placeholders": s.variables,
             "is_required": s.required, "condition": {"condition_key": None, "condition_operator": None,
                                                      "condition_value": None, "include_if_true": None, "include_if_false": None},
             "notes": None} for i, s in enumerate(segments, 1)]


def _pii(facts: list[RemovedFact]) -> list[dict]:
    seen, out = set(), []
    for fact in facts:
        key = (fact.kind, fact.variable)
        if key in seen:
            continue
        seen.add(key)
        where = sorted({f.section_id for f in facts if (f.kind, f.variable) == key})
        out.append({"type": fact.kind.replace("_", " "), "original_value_masked": f"[{fact.kind.replace('_', ' ')} removed]",
                    "replacement_placeholder": "{{%s}}" % fact.variable if fact.variable else "(removed, not rendered)",
                    "location": ", ".join(where), "handling": "replace_with_placeholder" if fact.variable else "removed_not_rendered"})
    return out


def _grounds_rule(grounds: list[str]) -> dict:
    """The drafting rule for the grounds section, told which grounds this template is approved for."""
    rule = dict(GROUNDS_RULE)
    rule["approved_clause_types"] = list(grounds)
    rule["drafting_instructions"] = GROUNDS_RULE["drafting_instructions"] + drafting_hint(grounds)
    return rule


FACTS_INSTRUCTIONS = ("Write the facts of the case as numbered paragraphs in the order of events, in the language and register of the "
                      "lawyer's own text: who the parties are, what happened and when, and how it led to this petition.")


def _ai_rules(segments: list[TemplateSegment], grounds: list[str]) -> list[dict]:
    """One drafting rule per AI-written section of the template (Claude may make a separate facts section besides the grounds)."""
    rules = []
    for segment in segments:
        if segment.section_type != "ai_generated_section" or len(segment.variables) != 1:
            continue
        rule = _grounds_rule(grounds)
        rule["section_id"], rule["section_name"], rule["placeholder"] = segment.section_id, segment.name, "{{" + segment.variables[0] + "}}"
        if segment.variables[0] != "grounds_section":
            rule["drafting_instructions"], rule["approved_clause_types"] = FACTS_INSTRUCTIONS, []
        rules.append(rule)
    return rules or [_grounds_rule(grounds)]


def build_document(meta: Meta, segments: list[TemplateSegment], registry: Registry, flags: list[Flag],
                   separate: list[dict], checks_ok: bool, grounds: list[str] | None = None) -> dict:
    fields = _fields(segments, registry)
    unused = [f["field_key"] for f in fields if f["field_key"] not in {v for s in segments for v in s.variables}
              and f["field_key"] not in ("grounds_facts_input",)]
    errors = [f.message for f in flags if f.severity == "blocker"]
    warnings = [f.message for f in flags if f.severity == "warning"]
    return {
        "validation_summary": {"template_name": meta.template_name, "previous_version": "0.0", "final_version": meta.version,
                               "status": "draft", "is_valid": checks_ok, "changes_made": [
                                   "Built automatically from an uploaded petition; every case-specific fact was replaced by a variable.",
                                   "Standard legal wording was kept as written."],
                               "errors_found": errors, "warnings": warnings, "legal_review_required": True,
                               "legal_review_questions": meta.review_questions},
        "template_metadata": {"template_name": meta.template_name, "petition_type": meta.petition_type,
                              "jurisdiction": meta.jurisdiction, "language": meta.language, "version": meta.version,
                              "status": "draft", "source_document_id": meta.source_id,
                              "template_summary": f"Draft built from an uploaded petition: {len(segments)} sections, "
                                                  f"{len(fields)} variables. Case facts removed; legal review required."},
        "document_structure": _sections(segments), "template_fields": fields, "conditional_logic": [],
        "ai_generated_sections": _ai_rules(segments, grounds or []), "pii_found": _pii(registry.facts), "separate_templates": separate,
        "quality_checks": {"all_placeholders_valid": checks_ok, "duplicate_placeholders_found": [],
                           "missing_required_fields": [], "unused_fields": unused, "ambiguous_conditions": [],
                           "unclassified_sections": [], "date_conflicts": [], "sensitive_allegations_control_present": False,
                           "legal_review_required": True,
                           "review_notes": "Built by the template builder. A lawyer must approve before use."}}
