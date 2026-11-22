"""Fills a stored template with a case's facts and returns document blocks. It never asks a model to write the
petition: every word comes from the template or from the case facts. Nothing here logs case data."""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional, Union

from app.petition.db.template_definition_repository import SectionDef, TemplateDefinition
from app.petition.services import case_facts as cf

PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")
BLANK_LINE = "________"
BLANK_LINE_FIELDS = ("case_number", "case_year")
CENTERED = ("court_heading", "party_block", "petition_title", "counsel_backing_page")
# Tamil wording for these two cases is not approved yet, so the sentences are left out of the petition.
UNAPPROVED_SECTIONS = ("jurisdiction_petitioner_left", "jurisdiction_both_left")
CONTINUES_PREVIOUS = ("dowry_clause", "jurisdiction_respondent_left", "jurisdiction_petitioner_left",
                      "jurisdiction_both_left", "jurisdiction_closing")
GENDER_TA = {"male": "ஆண்", "female": "பெண்"}
DOCUMENT_TYPE_TA = {"original": "அசல்", "photocopy": "நகல்"}  # no approved Tamil label exists for certified_copy
DEFAULT_TABLE_HEADER = ["எண்", "தேதி", "ஆவணங்கள்", "விபரம்"]


class RenderError(Exception):
    def __init__(self, message: str, details: Optional[list[str]] = None) -> None:
        super().__init__(message)
        self.details = details or []


class MissingRequiredFields(RenderError):
    pass


class InvalidCaseData(RenderError):
    pass


class UnresolvedPlaceholders(RenderError):
    pass


@dataclass(frozen=True)
class Paragraph:
    text: str
    align: str = "both"
    bold: bool = False
    section: str = ""  # template section the line came from; the layout is chosen per section
    underline: bool = False
    first_indent_cm: float = 0.0
    left_indent_cm: float = 0.0
    tab_right: bool = False  # "left<TAB>right": the right part sits at the right margin
    keep_with_next: bool = False
    page_break_before: bool = False
    after_pt: Optional[float] = None


@dataclass(frozen=True)
class Table:
    rows: list[list[str]]


Block = Union[Paragraph, Table]


@dataclass
class RenderResult:
    blocks: list[Block] = field(default_factory=list)
    pending_sections: list[str] = field(default_factory=list)
    skipped_sections: list[str] = field(default_factory=list)


def format_date(value: object) -> str:
    parsed = cf.parse_iso(value)
    return parsed.strftime("%d.%m.%Y") if parsed else str(value)


def children_clause(children: list[dict]) -> str:
    """One clause per child, in the source pattern 'கடந்த <date> <name> என்ற <gender> குழந்தை பிறந்தது'.
    How several children are joined is not in the source petition and needs a Tamil lawyer's approval."""
    return ", ".join(f"கடந்த {format_date(c['date_of_birth'])} {c['name'].strip()} என்ற "
                     f"{GENDER_TA[cf.normalize_gender(c['gender'])]} குழந்தை பிறந்தது" for c in children)


def document_rows(documents: list[dict]) -> list[list[str]]:
    rows, problems = [], []
    for number, doc in enumerate(documents, 1):
        label = DOCUMENT_TYPE_TA.get(doc.get("document_type"))
        if label is None:
            problems.append(f"document {number}: '{doc.get('document_type')}' has no approved Tamil label")
            continue
        when = format_date(doc["document_date"]) if doc.get("document_date") else ""
        rows.append([str(doc.get("serial_number") or number), when, str(doc["document_name"]).strip(), label])
    if problems:
        raise InvalidCaseData("A document type cannot be written in Tamil yet", problems)
    return rows


def _matched_rules(definition: TemplateDefinition, values: dict) -> tuple[set, set]:
    includes, excludes = set(), set()
    for rule in definition.rules:
        if rule.operator == "equals" and values.get(rule.condition_key) == rule.value:
            includes.add(rule.include_section_id)
            if rule.exclude_section_id:
                excludes.add(rule.exclude_section_id)
    return includes, excludes


def _context(definition: TemplateDefinition, values: dict, pending: list[str]) -> dict:
    types = {f.key: f.type for f in definition.fields}
    context: dict = {}
    for key, value in values.items():
        if cf.is_blank(value) or isinstance(value, (list, dict)):
            continue
        context[key] = format_date(value) if types.get(key) == "date" else str(value)
    for key in BLANK_LINE_FIELDS:
        context.setdefault(key, BLANK_LINE)
    if values.get("has_children") is True and cf.children_complete(values.get("children")):
        context["children"] = children_clause(values["children"])
    for section_id in definition.ai_section_ids:
        context[section_id] = values.get(section_id) or ""
    return context


def _fill(text: str, context: dict) -> str:
    return PLACEHOLDER.sub(lambda m: context[m.group(1)] if m.group(1) in context else m.group(0), text)


def _section_blocks(section: SectionDef, text: str, values: dict, blocks: list[Block]) -> list[Block]:
    align = "center" if section.section_id in CENTERED else "both"
    out: list[Block] = []
    for line in (ln.strip() for ln in text.split("\n")):
        if not line:
            continue
        if line == "{{documents}}":
            header = DEFAULT_TABLE_HEADER
            if out and isinstance(out[-1], Paragraph) and " | " in out[-1].text:
                header = [c.strip() for c in out.pop().text.split("|")]
            out.append(Table([header] + document_rows(values.get("documents") or [])))
        else:
            out.append(Paragraph(line, align=align, bold=section.section_id in CENTERED[:3],
                                   section=section.section_id))
    if section.section_id in CONTINUES_PREVIOUS and blocks and isinstance(blocks[-1], Paragraph) and out \
            and isinstance(out[0], Paragraph):
        previous = blocks.pop()
        out[0] = Paragraph(f"{previous.text} {out[0].text}", previous.align, previous.bold, previous.section)
    return out


def render(definition: TemplateDefinition, case_data: dict, today: Optional[date] = None,
           drafts: Optional[dict[str, list[str]]] = None) -> RenderResult:
    """Raises MissingRequiredFields, InvalidCaseData or UnresolvedPlaceholders; a result is always complete. `drafts` holds the
    paragraphs Claude wrote for free-text sections the lawyer left empty (see ai_section_writer); they are numbered here."""
    values = cf.effective_fields(case_data)
    missing = cf.missing_keys(definition.fields, values)
    if missing:
        raise MissingRequiredFields("Required details are missing", missing)
    problems = cf.validate_dates(values, today)
    if problems:
        raise InvalidCaseData("Some dates are not valid", problems)
    includes, excludes = _matched_rules(definition, values)
    excludes = excludes | set(UNAPPROVED_SECTIONS)
    result, pending = RenderResult(), []
    context = _context(definition, values, pending)
    for section in definition.sections:
        active = section.section_id not in excludes and (not section.condition_key or section.section_id in includes)
        if section.type == "remove" or not active:
            result.skipped_sections.append(section.section_id)
            continue
        if section.section_id in definition.ai_section_ids and not context.get(section.section_id):
            drafted = (drafts or {}).get(section.section_id)
            from_facts = (_numbered(drafted, _next_number(result.blocks)) if drafted
                          else _from_lawyer_facts(section.section_id, values, _next_number(result.blocks)))
            if from_facts:
                context[section.section_id] = from_facts
            else:  # no grounds text and no incidents given: say so clearly instead of leaving a gap
                context[section.section_id] = f"[{section.section_id.upper()}_PENDING]"
                result.pending_sections.append(section.section_id)
        result.blocks += _section_blocks(section, _fill(section.text, context), values, result.blocks)
    leftovers = sorted({m for b in result.blocks for m in PLACEHOLDER.findall(_text_of(b))})
    if leftovers:
        raise UnresolvedPlaceholders("Some placeholders could not be filled", leftovers)
    return result


def _text_of(block: Block) -> str:
    return block.text if isinstance(block, Paragraph) else " ".join(c for row in block.rows for c in row)


# When the lawyer wrote no separate grounds text, the grounds are the lawyer's own incident text from the chat.
AI_SECTION_SOURCE = {"grounds_section": "grounds_facts_input", "sensitive_grounds_section": "sensitive_allegations_input"}
NUMBERED_LINE = re.compile(r"^\d+[.)]\s")


def _next_number(blocks: list[Block]) -> int:
    """The number after the last numbered paragraph already written; 2 when there is none (paragraph 1 is the marriage)."""
    last = 0
    for block in blocks:
        match = NUMBERED_LINE.match(block.text) if isinstance(block, Paragraph) else None
        if match:
            last = int(re.match(r"\d+", block.text).group())  # type: ignore[union-attr]
    return last + 1 if last else 2


def _from_lawyer_facts(section_id: str, values: dict, start: int = 2) -> str:
    """The lawyer's incident text as numbered paragraphs, continuing after the clauses already written. Not rewritten
    or added to; text that already carries its own numbers is kept as typed."""
    text = values.get(AI_SECTION_SOURCE.get(section_id, ""))
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()] if not cf.is_blank(text) else []
    if lines and all(NUMBERED_LINE.match(line) for line in lines):
        return "\n".join(lines)
    return "\n".join(f"{number}. {line}" for number, line in enumerate(lines, start=start))


def _numbered(paragraphs: list[str], start: int) -> str:
    """Drafted paragraphs, numbered to continue the clauses already written."""
    return "\n".join(f"{number}. {NUMBERED_LINE.sub('', p.strip())}" for number, p in enumerate(paragraphs, start=start) if p.strip())
