"""How each section of the petition is laid out, copied from the formatting of the real Tamil court petitions in
the firm's files (A4, 14 pt, bold centred court heading, party lines with the role at the right edge, bold and
underlined headings, 1.27 cm first-line indent, signatures on the right, a bordered documents table).

Only formatting lives here: no wording is added or changed."""
import re
from typing import Callable

from app.petition.services.template_renderer import Block, Paragraph, Table

ROMAN_HEADING = re.compile(r"^(?:I|II|III|IV|V|VI|VII|VIII)\.\s")
SIGNATURE_WORDS = ("வழக்கறிஞர்", "மனுதாரர்")
FIRST_INDENT_CM = 1.27
SIGNATURE_INDENT_CM = 10.2  # the signature block sits in the right half of the page
SHORT_HEADING_CHARS = 60


def _text(block: Block) -> str:
    return block.text if isinstance(block, Paragraph) else ""


def _is_heading(text: str) -> bool:
    return bool(ROMAN_HEADING.match(text)) and len(text) <= SHORT_HEADING_CHARS


def _heading(text: str) -> Paragraph:
    text = text.replace(" :-", " :-")  # keep the ":-" on the same line as the word before it
    return Paragraph(text, align="left", bold=True, underline=True, keep_with_next=True)


def _body(text: str) -> Paragraph:
    if ROMAN_HEADING.match(text):  # a numbered point such as "IV. ..." is bold, like the I. and II. paragraphs
        return Paragraph(text, align="both", bold=True)
    return Paragraph(text, align="both", first_indent_cm=FIRST_INDENT_CM)


def _signature(text: str, keep: bool = False) -> Paragraph:
    return Paragraph(text, align="both", bold=True, left_indent_cm=SIGNATURE_INDENT_CM, first_indent_cm=FIRST_INDENT_CM,
                     keep_with_next=keep)


def court_heading(blocks: list[Block]) -> list[Block]:
    return [Paragraph(_text(b), align="center", bold=index == 0, after_pt=12) for index, b in enumerate(blocks)]


def party_block(blocks: list[Block]) -> list[Block]:
    """'name <tab> மனுதாரர்', '-/எதிர்/-', 'name <tab> எதிர்மனுதாரர்': the role goes to the right edge."""
    lines = [_text(b) for b in blocks]
    if len(lines) != 5:
        return [Paragraph(line, align="center") for line in lines]
    return [Paragraph(f"{lines[0]}\t{lines[1]}", align="left", bold=True, tab_right=True),
            Paragraph(lines[2], align="center"),
            Paragraph(f"{lines[3]}\t{lines[4]}", align="left", bold=True, tab_right=True)]


def title(blocks: list[Block]) -> list[Block]:
    return [Paragraph(_text(b), align="center", bold=True, underline=True, keep_with_next=True, after_pt=12) for b in blocks]


def petitioner_details(blocks: list[Block]) -> list[Block]:
    """'I. மனுதாரர்:-' and the details are one bold paragraph; the counsel's address follows, centred."""
    lines = [_text(b) for b in blocks]
    if len(lines) != 3:
        return respondent_details(blocks)
    label, colon, counsel = lines[2].partition(": ")
    out: list[Block] = [Paragraph(f"{lines[0]} {lines[1]}", align="both", bold=True)]
    if colon:
        out += [Paragraph(label, align="center", bold=True, underline=True, keep_with_next=True),
                Paragraph(counsel, align="center", bold=True)]
    else:
        out.append(Paragraph(lines[2], align="center", bold=True))
    return out


def respondent_details(blocks: list[Block]) -> list[Block]:
    return [Paragraph(_text(b), align="both", bold=True, keep_with_next=True) for b in blocks]


def body(blocks: list[Block]) -> list[Block]:
    return [_body(_text(b)) if isinstance(b, Paragraph) else b for b in blocks]


def headed_body(blocks: list[Block]) -> list[Block]:
    """Short 'III. வழக்கு மூலம்' style lines become underlined headings; the rest is indented body text."""
    return [(_heading(_text(b)) if _is_heading(_text(b)) else _body(_text(b))) if isinstance(b, Paragraph) else b
            for b in blocks]


def prayer(blocks: list[Block]) -> list[Block]:
    return [Paragraph(_text(b), align="both", bold=True, keep_with_next=True) for b in blocks]


def verification(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    lines = [_text(b) for b in blocks]
    for index, line in enumerate(lines):
        if line in SIGNATURE_WORDS:  # the signature words stay together, and with the place and date above
            out.append(_signature(line, keep=index + 1 < len(lines) and lines[index + 1] in SIGNATURE_WORDS))
        elif line.startswith(("இடம்", "தேதி")):
            out.append(Paragraph(line, align="left", bold=True, after_pt=2, keep_with_next=True))
        else:
            out.append(_body(line))
    return out


def documents(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    for block in blocks:
        if isinstance(block, Table):
            out.append(block)
        elif _is_heading(_text(block)) or ROMAN_HEADING.match(_text(block)):
            out.append(_heading(_text(block)))
        elif _text(block) in SIGNATURE_WORDS:
            out.append(_signature(_text(block)))
        else:
            out.append(Paragraph(_text(block), align="left"))
    return out


def addresses(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    for block in blocks:
        line = _text(block)
        if ROMAN_HEADING.match(line):
            out.append(_heading(line))
        elif line in SIGNATURE_WORDS:
            out.append(_signature(line))
        else:
            out.append(Paragraph(line, align="left", bold=line.endswith(":-"), after_pt=2, keep_with_next=line.endswith(":-")))
    return out


def backing_page(blocks: list[Block]) -> list[Block]:
    """The filing cover sheet: starts on a new page, everything centred, the title bold and underlined."""
    lines = [_text(b) for b in blocks]
    out: list[Block] = []
    for index, line in enumerate(lines):
        if line.startswith("---") and index > 0:  # "---மனுதாரர்" belongs on the name's line, at the right edge
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        page_break = index == 0
        if following.startswith("---"):
            out.append(Paragraph(f"{line}\t{following.lstrip('-')}", align="left", bold=True, tab_right=True,
                                 page_break_before=page_break, after_pt=10))
            continue
        is_title = "13(1)(ia)" in line or line.startswith("மனுதாரர் இந்து")
        out.append(Paragraph(line, align="center", bold=index < 3 or is_title, underline=is_title,
                             page_break_before=page_break, after_pt=10))
    return out


STYLES: dict[str, Callable[[list[Block]], list[Block]]] = {
    "court_heading": court_heading, "party_block": party_block, "petition_title": title,
    "petitioner_details": petitioner_details, "respondent_details": respondent_details,
    "jurisdiction_opening": headed_body, "court_fee": headed_body, "prayer": prayer, "verification": verification,
    "documents_list": documents, "address_list": addresses, "counsel_backing_page": backing_page,
}


def style_section(section_id: str, blocks: list[Block]) -> list[Block]:
    """Sections not listed (marriage, children, grounds, separation, reasons, ...) are indented justified text."""
    return STYLES.get(section_id, body)(blocks)




def style_blocks(blocks: list[Block]) -> list[Block]:
    """Group the lines by template section (a table stays with the section before it) and style each group."""
    groups: list[tuple[str, list[Block]]] = []
    for block in blocks:
        name = block.section if isinstance(block, Paragraph) else (groups[-1][0] if groups else "")
        if groups and groups[-1][0] == name:
            groups[-1][1].append(block)
        else:
            groups.append((name, [block]))
    return [styled for name, group in groups for styled in style_section(name, group)]


__all__ = ["style_blocks", "style_section"]
