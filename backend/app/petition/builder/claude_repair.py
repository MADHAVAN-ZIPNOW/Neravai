"""Claude repairs its own template when the checks find a problem (owner request 2026-11-22: "make Claude solve it on its own").

After the checks run, every problem they can name is sent back to Claude with the original petition and the current template:
facts still in the text, dates/amounts/numbers the pattern check found, and joined-up words from a badly read file. Claude
returns the corrected sections and, for any flagged number it is sure is legal wording (a statutory amount, a section number),
the reason. Then everything is checked again from scratch, including a fresh independent audit. Code still decides: a number
Claude keeps only passes if the fresh audit also finds no client fact in the template, and the lawyer sees a note. At most
MAX_ROUNDS repairs. Nothing sent or received is logged.
"""
import json
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.petition.builder.claude_review import (SCHEMA as REVIEW_SCHEMA, SECTION, VARIABLE, ReviewFailed, _ask, audit)
from app.petition.builder.detect import find_structured
from app.petition.builder.model import TemplateSegment
from app.petition.builder.verify import RESIDUAL_BLOCKERS
from app.petition.builder.textutil import strip_placeholders

MAX_ROUNDS = 2
KEPT = {"type": "object", "additionalProperties": False, "required": ["text", "reason"],
        "properties": {"text": {"type": "string"}, "reason": {"type": "string"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["sections", "variables", "removed_facts", "kept_legal_wording"],
          "properties": {"sections": {"type": "array", "items": SECTION}, "variables": {"type": "array", "items": VARIABLE},
                         "removed_facts": REVIEW_SCHEMA["properties"]["removed_facts"],
                         "kept_legal_wording": {"type": "array", "items": KEPT}}}
SYSTEM = """You made a petition TEMPLATE from an ORIGINAL petition, and the automatic checks found problems in it (listed below).
Fix every problem and return the whole corrected template (same section ids where they still fit).
- A case fact still in the text (name, place, date, year, number, amount, story of this case): replace it with a {{variable}} (reuse
  existing variable names; declare new ones in `variables`) or remove it; story belongs in {{facts_paragraph}} / {{grounds_section}}.
- A flagged date, amount or number that is really LEGAL WORDING (an amount or year fixed by a statute, a section or rule number,
  a standard court-fee rate), not a fact of this case: keep it and list it in kept_legal_wording with a short reason. Only when sure.
- Words run together from a badly read file: write them with correct spacing, exactly as the original's wording.
Keep all other legal wording exactly as it is. removed_facts: every case string you removed in this repair."""


@dataclass
class Repair:
    sections: list[dict]
    variables: list[dict]
    removed_facts: list[str]
    kept_legal: list[str] = field(default_factory=list)  # flagged strings Claude says are legal wording
    leftovers: list[str] = field(default_factory=list)  # the fresh audit's findings after the repair


def pattern_hits(sections: list[TemplateSegment]) -> list[str]:
    """The dates, amounts and numbers the pattern check would block on, as written in the template."""
    hits = []
    for section in sections:
        if section.section_type == "ai_generated_section":
            continue
        text = strip_placeholders(section.text)
        hits += [text[h.start:h.end] for h in find_structured(text) if h.kind in RESIDUAL_BLOCKERS]
    return list(dict.fromkeys(h.strip() for h in hits if h.strip()))


def problems_for(facts_left: list[str], numbers: list[str], joined_words: bool) -> list[str]:
    out = [f"Case fact still in the template: {f!r}" for f in facts_left]
    out += [f"Flagged date/amount/number: {n!r}" for n in numbers]
    if joined_words:
        out.append("The original file was read with words run together; make sure every word in the template is spaced correctly.")
    return out


def repair(source_text: str, sections: list[TemplateSegment], problems: list[str],
           run_query: Optional[Callable] = None) -> Optional[Repair]:
    """Claude's corrected template plus a fresh audit; None when Claude could not do it (the build stays as it was)."""
    current = [{"section_id": s.section_id, "name": s.name, "section_type": s.section_type, "text": s.text} for s in sections]
    prompt = (f"ORIGINAL PETITION:\n<<<\n{source_text[:120_000]}\n>>>\n\nCURRENT TEMPLATE (sections as JSON):\n"
              + json.dumps(current, ensure_ascii=False) + "\n\nPROBLEMS FOUND BY THE CHECKS:\n- " + "\n- ".join(problems))
    try:
        data = _ask(prompt, SYSTEM, SCHEMA, run_query)
    except ReviewFailed:
        return None
    fixed = [s for s in data.get("sections", []) if str(s.get("text", "")).strip()]
    if not fixed:
        return None
    result = Repair(sections=fixed, variables=data.get("variables", []),
                    removed_facts=[str(f) for f in data.get("removed_facts", []) if str(f).strip()],
                    kept_legal=[str(k.get("text", "")).strip() for k in data.get("kept_legal_wording", []) if str(k.get("text", "")).strip()])
    result.leftovers = audit("\n\n".join(s["text"] for s in fixed), run_query, source_text)
    return result


READING = "the text was read with normal spacing"
PATTERNS = "no date, amount, ID or case number is left"


def adjust_checks(checks: list, sections: list[TemplateSegment], review, kept: list[str]) -> list:
    """Two checks judged again once Claude has rewritten and a fresh audit found no client fact:
    - joined words: measured on the finished template (Claude rewrote it with proper spacing), not on the badly read file;
    - numbers: those Claude kept as legal wording pass with a warning, only if they are ALL the numbers left."""
    from app.petition.builder.verify import Check, check_reading

    clean = review is not None and not review.leftovers
    if not clean:
        return checks
    out = []
    for check in checks:
        if check.name == READING and check.status == "fail":
            check = check_reading([_words_only(s.text) for s in sections if s.section_type != "ai_generated_section"])
        elif check.name == PATTERNS and check.status == "fail":
            left = pattern_hits(sections)
            if left and set(left) <= set(kept):
                check = Check(PATTERNS, "warn", f"{len(left)} number(s) kept as legal wording by Claude; the independent audit "
                              "found no client fact. Please confirm them.")
        out.append(check)
    return out


def failed_problems(checks: list, sections: list[TemplateSegment], facts_left: list[str]) -> list[str]:
    names = {c.name for c in checks if c.status == "fail"}
    numbers = pattern_hits(sections) if PATTERNS in names else []
    return problems_for(facts_left, numbers, READING in names) if (names & {READING, PATTERNS} or facts_left) else []


def _words_only(text: str) -> str:
    """The template's words for the spacing check: placeholders and letter-less runs (signature lines, dashes) are not words."""
    return " ".join(token for token in strip_placeholders(text).split() if any(ch.isalpha() for ch in token))
