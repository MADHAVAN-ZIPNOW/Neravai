"""Claude finishes the template (owner decision 2026-11-21: Claude is not restricted in the Template Builder).

The rules build a first draft (sections, facts found, variables). Claude then gets the ORIGINAL petition and that draft and returns the
finished template: every section's text with each case fact replaced by a {{variable}}, sections added, split or renamed where the rules
got the structure wrong, duplicate variables merged, the petition type, court and language, and the list of every fact it removed.
Code then checks Claude's work: placeholders must be valid names, the facts narrative and AI-written sections keep their single variable,
and a SECOND, independent Claude call audits the final text for any fact still left. Every fact either pass found must be absent from the
text, or the build is blocked (pipeline checks). Any failure keeps the rules draft. Nothing sent or received is logged.
"""
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

log = logging.getLogger("app.template_builder.claude")
PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]{0,59})\s*\}\}")
KEY = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
SECTION_TYPES = ["fixed_legal_text", "variable_text", "conditional_section", "optional_clause", "ai_generated_section", "formatting_only"]
FIELD_TYPES = ["text", "date", "number", "boolean", "address", "rich_text"]
MAX_SOURCE_CHARS = 120_000
TIMEOUT_S = 900.0
RETRY_WAITS_S = (0, 30, 90)  # a rate limit or dropped call is retried twice before the rules draft is kept
_slots = threading.BoundedSemaphore(max(1, int(os.environ.get("BUILDER_CLAUDE_CONCURRENCY") or 2)))


class ReviewFailed(Exception):
    """Claude could not finish the template; `code` (safe to show: no text) says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

SECTION = {"type": "object", "additionalProperties": False, "required": ["section_id", "name", "section_type", "text"],
           "properties": {"section_id": {"type": "string"}, "name": {"type": "string"}, "section_type": {"type": "string", "enum": SECTION_TYPES},
                          "text": {"type": "string"}}}
VARIABLE = {"type": "object", "additionalProperties": False, "required": ["key", "label", "field_type", "sensitive"],
            "properties": {"key": {"type": "string"}, "label": {"type": "string"}, "field_type": {"type": "string", "enum": FIELD_TYPES},
                           "sensitive": {"type": "boolean"}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["petition_type", "court", "language", "type_confidence", "sections", "variables", "removed_facts", "notes"],
          "properties": {"petition_type": {"type": "string"}, "court": {"type": "string"},
                         "language": {"type": "string", "enum": ["tamil", "english", "mixed"]},
                         "type_confidence": {"type": "number"}, "sections": {"type": "array", "items": SECTION},
                         "variables": {"type": "array", "items": VARIABLE}, "removed_facts": {"type": "array", "items": {"type": "string"}},
                         "notes": {"type": "array", "items": {"type": "string"}}}}
AUDIT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["leftover_facts"],
                "properties": {"leftover_facts": {"type": "array", "items": {"type": "string"}}}}

SYSTEM = """You turn an uploaded Indian court petition (Tamil Nadu; Tamil, English or mixed) into a reusable petition TEMPLATE for a law firm.
You get the original petition text and a first draft made by rules. Return the finished template.

A template keeps the firm's legal wording exactly as written in the original (do not paraphrase or 'improve' fixed legal text, keep the
language, spelling and numbering) and replaces EVERY case-specific fact with a {{variable}}: names of parties, parents, advocates,
witnesses, officers; ages; addresses, villages, streets, localities; dates and years tied to this case (case/crime/FIR numbers and their
years, filing and signing dates); places of events; amounts; property, survey, vehicle, phone, ID numbers; police stations; charge
sections of THIS case (e.g. 'u/s 331(4), 305 BNS' -> {{offence_sections}}); relationships written with a name (S/o X, க/பெ. X).
Phone numbers, e-mail addresses and Aadhaar/PAN numbers are never printed in a petition: remove them entirely (no variable).
Statute names and the sections the petition is FILED under (e.g. 'Section 13(1)(ia) of the Hindu Marriage Act, 1955', '480 BNSS') are
legal wording, not facts. Court type words (Family Court, Sub Court, Judicial Magistrate) are wording; the court's city is a fact.

Variables: reuse the draft's variable names and these standard names where they fit: {vocabulary}. One real-world item = one variable,
used everywhere it appears (all advocates of one side share advocate_name; the father's name is one variable even if written in two
places and forms). Invent clear snake_case names for anything else (offence_sections, crime_year, property_survey_number, ...). Declare
every variable you use in `variables` with an English label (Tamil text may follow in brackets), a field type and whether it is
sensitive (personal data).

The story of the case (what happened between the parties: incidents, allegations, events) is not reusable: the facts narrative section
must be exactly {{facts_paragraph}} and grounds that retell this case's events must be exactly {{grounds_section}}, each as an
ai_generated_section. Keep universal legal sentences (jurisdiction, limitation, court fee, 'no earlier petition', prayer wording) as text.

Sections: return the whole template as an ordered list. Keep the draft's section_id for sections you keep. Fix the structure where the
draft got it wrong: add sections it missed (use the ids court_heading, parties, petition_title, facts, grounds, jurisdiction,
limitation, court_fee, prayer, verification, counsel_cover where they fit, else a short snake_case id), restore legal wording the draft
dropped or garbled, remove duplicate or broken text. Leave out nothing of the original's legal wording.

removed_facts: every case-specific string you replaced or left out, spelled exactly as in the original (each name, place, number, date).
petition_type: short snake_case (divorce_mutual_consent, divorce_contested_cruelty, bail, anticipatory_bail, writ_mandamus,
interim_injunction, execution, motor_accident_claim, ...). court: the court type (e.g. 'Family Court', 'Sub Court', 'High Court').
notes: short notes for the reviewing lawyer (what you were unsure about), no client facts in them."""

AUDIT_SYSTEM = """You audit a petition TEMPLATE for a law firm. A template must contain no case-specific fact: no names of real people,
no ages, addresses, villages, dates or years of this case, case/crime/FIR numbers, amounts, ID or property numbers, police stations, or
charge sections of a specific case. {{variables}}, statute names, the sections a petition is filed under, court-type words and general
legal wording are fine. You also get the ORIGINAL petition: any sentence or phrase of the template that retells THIS case's story
(its incidents, allegations, events, what the parties did) is a leftover too, even with the names removed, because the story must be
a {{facts_paragraph}} / {{grounds_section}} variable. List every case-specific fact or story phrase still present, quoted exactly as
it appears in the template (a short exact phrase, not a paraphrase). Return an empty list if there is none."""


@dataclass
class Review:
    sections: list[dict]
    variables: list[dict]
    removed_facts: list[str]
    petition_type: str
    court: str
    language: str
    type_confidence: float
    notes: list[str] = field(default_factory=list)
    leftovers: list[str] = field(default_factory=list)  # what the audit still found (empty when clean)


def enabled() -> bool:
    return (os.environ.get("BUILDER_CLAUDE_REVIEW") or "true").strip().lower() not in ("0", "false", "no", "off")


def _ask(prompt: str, system: str, schema: dict, run_query: Optional[Callable] = None, effort: Optional[str] = None) -> Optional[dict]:
    from app.core.claude_subscription import ClaudeCallError, final_result, run_sync, sdk_query, subscription_options
    from app.petition.services.claude_petition_client import DEFAULT_MODEL

    model = os.environ.get("PETITION_CLAUDE_MODEL") or DEFAULT_MODEL
    options = subscription_options(model, system, effort or os.environ.get("BUILDER_CLAUDE_EFFORT") or "high",
                                   {"type": "json_schema", "schema": schema})
    code = "no_answer"
    for attempt, wait in enumerate(RETRY_WAITS_S):
        if attempt:
            time.sleep(wait)
        try:
            with _slots:  # at most BUILDER_CLAUDE_CONCURRENCY calls at once, however many builds run
                result = final_result(run_sync(run_query or sdk_query, prompt, options, TIMEOUT_S))
        except ClaudeCallError as error:
            code = error.code
            log.warning("claude template review failed code=%s attempt=%d", code, attempt + 1)
            if code == "claude_credentials":
                break  # retrying cannot fix a login problem
            continue
        data = result.structured_output
        if isinstance(data, dict):
            return data
        code = "no_structured_output"
    raise ReviewFailed(code)


def review(source_text: str, draft: list[dict], vocabulary: list[str], run_query: Optional[Callable] = None) -> Optional[Review]:
    """Claude's finished template, audited. None when the review is switched off; ReviewFailed(code) when Claude could not do it."""
    if not enabled():
        return None
    prompt = (f"ORIGINAL PETITION:\n<<<\n{source_text[:MAX_SOURCE_CHARS]}\n>>>\n\nRULES DRAFT (sections as JSON):\n"
              + json.dumps(draft, ensure_ascii=False))
    data = _ask(prompt, SYSTEM.replace("{vocabulary}", ", ".join(vocabulary)), SCHEMA, run_query)  # raises ReviewFailed
    if not data.get("sections"):
        raise ReviewFailed("no_sections")
    result = Review(sections=[s for s in data["sections"] if str(s.get("text", "")).strip()], variables=data.get("variables", []),
                    removed_facts=[f for f in data.get("removed_facts", []) if str(f).strip()],
                    petition_type=str(data.get("petition_type") or ""), court=str(data.get("court") or ""),
                    language=str(data.get("language") or ""), type_confidence=float(data.get("type_confidence") or 0),
                    notes=[str(n)[:300] for n in data.get("notes", [])][:10])
    if not result.sections:
        raise ReviewFailed("no_sections")
    result.leftovers = audit("\n\n".join(s["text"] for s in result.sections), run_query, source_text)
    return result


def audit(template_text: str, run_query: Optional[Callable] = None, source_text: str = "") -> list[str]:
    """An independent Claude read of the finished text: the case facts it still sees (only those really present in the text)."""
    original = f"\n\nORIGINAL PETITION:\n<<<\n{source_text[:MAX_SOURCE_CHARS]}\n>>>" if source_text else ""
    try:
        data = _ask(f"TEMPLATE:\n<<<\n{template_text}\n>>>{original}", AUDIT_SYSTEM, AUDIT_SCHEMA, run_query, effort="medium")
    except ReviewFailed:
        return ["(audit unavailable)"]  # never treated as clean: check_claude_facts turns this into a warning
    return [f for f in (str(x).strip() for x in data.get("leftover_facts", [])) if len(f) >= 2 and f in template_text]


def variables_in(text: str) -> list[str]:
    return list(dict.fromkeys(PLACEHOLDER.findall(text)))


def facts_left(text: str, facts: list[str]) -> list[str]:
    """Facts (from Claude's list, the audit or the rules) still written in the text. Placeholders are ignored."""
    plain = PLACEHOLDER.sub(" ", text)
    return [f for f in dict.fromkeys(facts) if len(f.strip()) >= 3 and f.strip() in plain]


def reviewer_for_builds() -> Optional[Callable[[str, list[dict], list[str]], Optional[Review]]]:
    """The reviewer the build jobs use: Claude when the petition features use Claude and the login is set, otherwise none."""
    from app.core.claude_subscription import token_ready
    from app.petition.services.claude_petition_client import petition_provider

    return review if enabled() and petition_provider() == "claude" and token_ready() else None


def repairer_for_builds() -> Optional[Callable]:
    """Claude repairing its own template when the checks find a problem; on whenever the reviewer is on."""
    from app.petition.builder.claude_repair import repair

    return repair if reviewer_for_builds() is not None else None
