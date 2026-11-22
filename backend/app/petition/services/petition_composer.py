"""Claude creates the petition from the stored template and the user's facts (owner request 2026-11-22), the same way it creates
the template from an uploaded petition.

Claude gets, section by section in the template's order: the stored template text (legal wording with {{blanks}}), the draft the
code filled in from the user's facts (a reference, not a constraint), and every case detail. It writes the complete petition:
the template's legal wording, every fact in its right place, the facts and grounds written properly, correct grammar and spelling
in the petition's language, wording that fits this case, nothing contradicting the details, numbering in order.

Code checks Claude's petition before anything is built:
- per section: no blank or pending marker left, no number the template/draft/details do not contain, and a legal (fixed) section
  must still read like the template's wording (similarity >= FIXED_MIN_SIMILARITY), else that section keeps the filled-in text;
- for the whole petition: every party name and date the draft contained must still be there, else Claude's version is not used;
- the documents table and the Word layout come from the template, untouched.
Returns None when Claude is off or fails or the whole-petition check fails (the caller then proofreads the filled-in draft instead).
"""
import difflib
import re
from dataclasses import replace
from typing import Optional

from app.core.claude_subscription import RunQuery
from app.petition.db.template_definition_repository import TemplateDefinition
from app.petition.services import case_facts as cf
from app.petition.services import claude_writer
from app.petition.services.template_renderer import Block, Paragraph, Table

NUMBERS = re.compile(r"\d+")
ENUMERATION = re.compile(r"^\s*(?:\d{1,3}|[IVXLC]{1,6})[.)]\s+")  # "6. " / "VII. ": paragraph numbering, not a fact
MARKERS = re.compile(r"\{\{|\}\}|_PENDING\]")
DATE = re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{4}\b")
FIXED_MIN_SIMILARITY = 0.5
COMPOSE_TIMEOUT_S = 300.0  # writing a whole petition takes longer than a reply
KEY_FIELDS = ("petitioner_name", "respondent_name")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["sections", "notes", "template_fixes"],
          "properties": {
              "sections": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["section_id", "paragraphs"],
                                                       "properties": {"section_id": {"type": "string"},
                                                                      "paragraphs": {"type": "array", "items": {"type": "string"}}}}},
              "notes": {"type": "array", "items": {"type": "string"}},
              "template_fixes": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                 "required": ["section_id", "template_text", "reason"],
                                 "properties": {"section_id": {"type": "string"}, "template_text": {"type": "string"},
                                                "reason": {"type": "string"}}}}}}
SYSTEM = """You are a senior advocate in Tamil Nadu drafting a petition for filing. You get the firm's stored TEMPLATE for this kind of
petition (section by section: its legal wording with {{blanks}}), a DRAFT where those blanks were filled from the case details, and
the CASE DETAILS the lawyer gave. Write the complete, final petition, section by section, in the template's language and order:
- keep the template's legal wording (it is the firm's approved language); correct only real mistakes in it;
- put every case detail in its right place; write the facts and grounds sections as proper numbered paragraphs from the details;
- make the wording fit THIS case (one or two petitioners, contested or mutual, gender), and remove any sentence that contradicts
  the details (e.g. dowry, children or property described when the details say there were none) or still holds test text;
- correct spelling, grammar and case endings; join or split sentences that are broken;
- numbering runs across sections: a statement that continues the numbered facts/grounds (e.g. when the parties separated, why the
  petition is filed) gets the next number, even when it sits in its own template section; no unnumbered line between numbered ones;
- never add a name, date, number, amount, place or allegation that is not in the case details or the draft.
Return every section id you were given, each as its list of paragraphs (headings and signature lines are paragraphs too, one per
line). Notes: short points the lawyer must check (missing or doubtful information), no more than 6.
Template_fixes: when the TEMPLATE's own wording is wrong for every case of this kind (a spelling or grammar mistake, a broken
sentence, a wrong word), give that section's corrected TEMPLATE text: the same {{blanks}} exactly, no case facts at all, only the
mistake corrected. Leave it empty when the template wording is fine; never list case-specific changes here."""


def _groups(blocks: list[Block]) -> list[tuple[str, list[int]]]:
    """Consecutive blocks of the same template section: (section id, block indexes)."""
    groups: list[tuple[str, list[int]]] = []
    for index, block in enumerate(blocks):
        section = block.section if isinstance(block, Paragraph) else (groups[-1][0] if groups else "")
        if groups and groups[-1][0] == section:
            groups[-1][1].append(index)
        else:
            groups.append((section, [index]))
    return groups


def _text(blocks: list[Block], indexes: list[int]) -> str:
    return "\n".join(blocks[i].text for i in indexes if isinstance(blocks[i], Paragraph))


def compose(definition: TemplateDefinition, values: dict, blocks: list[Block], fixes_out: Optional[list] = None,
            run_query: Optional[RunQuery] = None) -> Optional[tuple[list[Block], list[str]]]:
    groups = [(sid, idx) for sid, idx in _groups(blocks) if sid]
    templates = {s.section_id: s for s in definition.sections}
    details = "\n".join(f"- {k}: {v}" for k, v in values.items() if not cf.is_blank(v) and not str(k).endswith("_approved"))[:8000]
    parts = []
    for sid, idx in groups:
        section = templates.get(sid)
        parts.append(f"### section_id: {sid} ({section.name if section else sid}; {section.type if section else 'text'})\n"
                     f"TEMPLATE:\n{section.text if section else ''}\nDRAFT:\n{_text(blocks, idx)}")
    answer = claude_writer.ask_json(SYSTEM, f"CASE DETAILS:\n{details}\n\n" + "\n\n".join(parts), SCHEMA, run_query, effort="high",
                                    timeout_s=COMPOSE_TIMEOUT_S)
    if not isinstance(answer, dict):
        return None
    written = {str(s.get("section_id")): [str(p).strip() for p in s.get("paragraphs", []) if str(p).strip()]
               for s in answer.get("sections", [])}
    draft_all = "\n".join(b.text for b in blocks if isinstance(b, Paragraph))
    allowed = set(NUMBERS.findall(draft_all + details + "\n".join(s.text for s in definition.sections)))
    out: list[Block] = []
    for sid, idx in groups:
        new = written.get(sid)
        old = _text(blocks, idx)
        has_table = any(isinstance(blocks[i], Table) for i in idx)
        section = templates.get(sid)
        usable = bool(new) and not has_table and not any(MARKERS.search(p) for p in new) \
            and set(NUMBERS.findall("\n".join(ENUMERATION.sub("", p) for p in new))) <= allowed
        if usable and section is not None and section.type == "fixed_legal_text":
            usable = difflib.SequenceMatcher(None, old, "\n".join(new)).ratio() >= FIXED_MIN_SIMILARITY
        if not usable:
            out += [blocks[i] for i in idx]
            continue
        style = next(blocks[i] for i in idx if isinstance(blocks[i], Paragraph))
        out += [replace(style, text=p, page_break_before=style.page_break_before and n == 0) for n, p in enumerate(new)]
    final = "\n".join(b.text for b in out if isinstance(b, Paragraph))
    must_keep = [str(values[k]) for k in KEY_FIELDS if not cf.is_blank(values.get(k)) and str(values[k]) in draft_all]
    must_keep += [d for d in set(DATE.findall(draft_all))]
    if any(item not in final for item in must_keep):
        return None  # a party name or a date the draft had is gone: do not trust this version
    notes = [str(n).strip()[:300] for n in answer.get("notes", []) if str(n).strip()][:6]
    if fixes_out is not None:  # the caller saves accepted ones as a new draft version of the template (template_fixes)
        fixes_out.extend(f for f in answer.get("template_fixes", []) if isinstance(f, dict))
    return out, notes
