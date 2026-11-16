"""Builds the template sections from the masked petition: standard clauses stay as fixed text, the story clauses become
one grounds placeholder, the documents table becomes {{documents}}, and a court-heading variable is guaranteed."""
import re
from typing import Callable, Optional

from app.petition.builder.clauses import split_clause
from app.petition.builder.facts import Hit, mask
from app.petition.builder.model import Flag, Segment, TemplateSegment
from app.petition.builder.registry import Registry
from app.petition.builder.textutil import PLACEHOLDER
from app.petition.builder.vocabulary import DOCUMENTS, GROUNDS_INPUT, GROUNDS_SECTION, VariableSpec

NUMBER_LEAD = re.compile(r"^\s*\(?\d{1,3}[.)]\s*")
TYPES = {"court_heading": "variable_text", "party_block": "variable_text", "title": "fixed_legal_text",
         "details": "variable_text", "prayer": "fixed_legal_text", "verification": "fixed_legal_text",
         "documents": "variable_text", "addresses": "variable_text", "counsel": "formatting_only"}
NAMES = {"court_heading": "Court heading and case number", "party_block": "Parties", "title": "Petition title",
         "prayer": "Prayer", "verification": "Verification", "documents": "Documents relied on",
         "addresses": "Addresses for service", "counsel": "Counsel's cover page"}


PHONE_LABEL_ONLY = re.compile(r"^\W*(?:(?:cell|mobile|mob|phone|ph|contact|tel)[\s.]*(?:no|number)?|(?:தொலைபேசி|கைபேசி|செல்)\s*(?:எண்)?)"
                              r"[\s.:\-–/,]*$", re.I)  # 'Cell.No : ,.' is what is left once the numbers are removed
SAME_PLACEHOLDER_TWICE = re.compile(r"(\{\{[^{}]+\}\})(?:\s+\1)+")
PAGE_MARK = re.compile(r"\s*[-–—]\s*\d{1,3}\s*[-–—]\s*$")  # a printed page number such as "-5-" is noise, not wording


def _text(seg: Segment, hits: list[list[Hit]], marker: str = "{{%s}}") -> str:
    lines = [PAGE_MARK.sub("", mask(p.text, h, marker).strip()).strip() for p, h in zip(seg.paras, hits)]
    out: list[str] = []
    for line in (SAME_PLACEHOLDER_TWICE.sub(r"\1", ln) for ln in lines):  # a two-word name replaced word by word
        if PHONE_LABEL_ONLY.match(line):  # 'Cell No:- / .' is what is left of a label once its number is removed
            continue
        # three advocates become three identical lines of one placeholder: keep one
        if line and not (out and _only_placeholders(line) and _bare(line) == _bare(out[-1])):
            out.append(line)
    return "\n".join(out)


def _bare(line: str) -> str:
    return re.sub(r"[\s,.;:()\[\]-]", "", line)


def _only_placeholders(line: str) -> bool:
    """True for a line that is nothing but {{variables}} and punctuation."""
    return "{{" in line and not _bare(PLACEHOLDER.sub("", line))


masked_text = _text  # public name for the batch comparison, which hashes the masked sentences


def _variables(text: str) -> list[str]:
    return list(dict.fromkeys(PLACEHOLDER.findall(text)))


def _documents_text(seg: Segment, registry: Registry) -> str:
    """The heading and the table's header row are kept; every document row becomes the single {{documents}} line."""
    registry.specs["documents"] = DOCUMENTS
    out, rows_seen = [], False
    for para in seg.paras:
        if para.table:
            if not rows_seen and out and " | " in para.text and not any(c.isdigit() for c in para.text):
                out.append(para.text.strip())  # the header row
            if not rows_seen:
                out.append("{{documents}}")
            rows_seen = True
        elif not rows_seen or not re.match(r"^\s*\d+[.)]?\s", para.text):
            out.append(para.text.strip())
    if not rows_seen:
        out.append("{{documents}}")
    return "\n".join(line for line in out if line)


def _court_heading_fallback(text: str, registry: Registry, flags: list[Flag]) -> str:
    """No court place was found, so the first line that names the court becomes one variable: no court is ever hard-coded."""
    if "{{court_city}}" in text or "{{court_heading}}" in text:
        return text
    lines = text.split("\n")
    index = next((i for i, ln in enumerate(lines) if re.search(r"court|நீதிமன்ற", ln, re.I)), 0)
    lines[index] = "{{court_heading}}"
    registry.specs["court_heading"] = VariableSpec("court_heading", "Court heading", "text", False, "non-empty",
                                                   "IN THE COURT OF THE EXAMPLE JUDGE")
    flags.append(Flag("warning", "court_heading_variable", "The court's place was not recognised, so the whole court line "
                      "became one variable (court_heading).", "court_heading"))
    return "\n".join(lines)


def _grounds_section(count: int) -> TemplateSegment:
    return TemplateSegment("grounds_section", "Facts and grounds", "ai_generated_section", "{{grounds_section}}",
                           f"[{count} case-specific paragraph(s) removed]", ["grounds_section"], True, 0.8)


def assemble(segments: list[Segment], hits: dict[str, list[list[Hit]]], registry: Registry,
             ask: Optional[Callable[[str], Optional[str]]] = None,
             known: Optional[Callable[[str], bool]] = None) -> tuple[list[TemplateSegment], list[Flag], list[dict]]:
    """Returns (template sections, flags, separate filings found in the same file)."""
    flags: list[Flag] = []
    separate: list[dict] = []
    out: list[TemplateSegment] = []
    narrative_count, grounds_at = 0, None
    for seg in segments:
        seg_hits = hits[seg.section_id]
        if seg.kind == "separate":
            separate.append({"template_name": seg.section_id, "document_type": _first_line(seg), "reason":
                             "A separate filing bundled in the source file; it needs its own template.",
                             "source_section_ids": [seg.section_id]})
            continue
        if seg.kind == "clause":
            decision = split_clause(_text(seg, seg_hits), ask, known)
            if decision.kept:  # standard wording stays, in its place
                body = NUMBER_LEAD.sub("", decision.kept) if grounds_at is not None else decision.kept
                out.append(TemplateSegment(seg.section_id, f"Clause ({seg.section_id})", "variable_text" if _variables(body)
                                           else "fixed_legal_text", body, "[standard wording kept; facts masked]",
                                           _variables(body), True, decision.confidence))
            if decision.removed_sentences:  # the story goes to the one grounds section
                narrative_count += 1
                if grounds_at is None:
                    grounds_at = len(out)
                    out.append(_grounds_section(0))
                if decision.confidence < 0.7:
                    flags.append(Flag("warning", "clause_doubtful", "A clause was treated as case story to be safe "
                                      f"({'; '.join(dict.fromkeys(decision.reasons))}); check that it holds no standard wording.",
                                      seg.section_id))
            continue
        text = _documents_text(seg, registry) if seg.kind == "documents" else _text(seg, seg_hits)
        if seg.kind == "court_heading":
            text = _court_heading_fallback(text, registry, flags)
        name = NAMES.get(seg.kind) or ("Petitioner details" if seg.role == "petitioner" else "Respondent details"
                                       if seg.role == "respondent" else "Party details")
        out.append(TemplateSegment(seg.section_id, name, TYPES.get(seg.kind, "fixed_legal_text"), text,
                                   _text(seg, seg_hits, "[MASKED]") if seg.kind != "documents" else text,
                                   _variables(text), seg.kind not in ("counsel",), 0.85))
    _finish_grounds(out, grounds_at, narrative_count, registry, flags)
    _number_clauses(out, grounds_at)
    return out, flags, separate


def _first_line(seg: Segment) -> str:
    return " ".join(seg.paras[0].text.split())[:60]


def _finish_grounds(out: list[TemplateSegment], grounds_at: Optional[int], count: int, registry: Registry,
                    flags: list[Flag]) -> None:
    """Every petition needs a place for its facts. If no story clause was found, one is added before the prayer."""
    registry.specs["grounds_facts_input"], registry.specs["grounds_section"] = GROUNDS_INPUT, GROUNDS_SECTION
    if grounds_at is None:
        at = next((i for i, s in enumerate(out) if s.section_id.startswith("prayer")), len(out))
        out.insert(at, _grounds_section(0))
        flags.append(Flag("info", "no_story_found", "No clause describing the dispute was found; a facts-and-grounds "
                          "section was added before the prayer.", "grounds_section"))
    else:
        out[grounds_at] = _grounds_section(count)
        flags.append(Flag("info", "story_merged", f"{count} case-specific clause(s) were replaced by one grounds section. "
                          "The lawyer supplies those facts for each new case.", "grounds_section"))


def _number_clauses(out: list[TemplateSegment], grounds_at: Optional[int]) -> None:
    """Clauses before the grounds are numbered 1, 2, ... in order; the grounds continue from the next number."""
    index = next((i for i, s in enumerate(out) if s.section_id == "grounds_section"), len(out))
    number = 1
    for seg in out[:index]:
        if seg.section_id.startswith("clause"):
            seg.text = f"{number}. {NUMBER_LEAD.sub('', seg.text)}"
            number += 1
