"""Builds the DOCX draft from rendered blocks, using the template's own DOCX file for styles, headers and footers.
The page is always A4 and laid out like the firm's real petitions (see petition_layout.py).
python-docx is a local library: nothing is sent anywhere."""
import io
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from app.petition.services.local_template_storage import check_docx
from app.petition.services.petition_layout import style_blocks
from app.petition.services.template_renderer import Block, Paragraph, Table

TAMIL_FONT = "TAU-Marutham"  # the font the firm's petitions use for Tamil
FONT_SIZE = Pt(14)
# A4 (21 x 29.7 cm). A wider left margin leaves room for binding, as on court paper.
PAGE_WIDTH, PAGE_HEIGHT = Cm(21.0), Cm(29.7)
LEFT_CM, RIGHT_CM = 3.0, 2.0
MARGINS = {"left_margin": Cm(LEFT_CM), "right_margin": Cm(RIGHT_CM), "top_margin": Cm(2.5), "bottom_margin": Cm(2.0)}
CONTENT_WIDTH_CM = 21.0 - LEFT_CM - RIGHT_CM
LINE_SPACING = 1.25
SPACE_AFTER = Pt(10)
CELL_SPACE_AFTER = Pt(2)
COLUMN_SHARE = (0.12, 0.20, 0.50, 0.18)  # number, date, document, original/copy
ALIGNMENTS = {"center": WD_ALIGN_PARAGRAPH.CENTER, "both": WD_ALIGN_PARAGRAPH.JUSTIFY, "left": WD_ALIGN_PARAGRAPH.LEFT}


def _style_run(run) -> None:
    """Same size for Latin and Tamil (Word keeps a separate size for complex scripts)."""
    run.font.size = FONT_SIZE
    properties = run._element.get_or_add_rPr()
    properties.get_or_add_rFonts().set(qn("w:cs"), TAMIL_FONT)
    size_cs = OxmlElement("w:szCs")
    size_cs.set(qn("w:val"), str(int(FONT_SIZE.pt * 2)))
    properties.append(size_cs)


def _a4_page(document) -> None:
    for section in document.sections:
        section.page_width, section.page_height = PAGE_WIDTH, PAGE_HEIGHT
        for name, value in MARGINS.items():
            setattr(section, name, value)


def _page_numbers(document) -> None:
    """A centred page number in the footer of every page (the template's own footer text is replaced)."""
    for section in document.sections:
        paragraph = section.footer.paragraphs[0]
        for run in list(paragraph.runs):
            run._element.getparent().remove(run._element)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run()
        for kind, text in (("begin", None), (None, " PAGE "), ("end", None)):
            if kind:
                mark = OxmlElement("w:fldChar")
                mark.set(qn("w:fldCharType"), kind)
            else:
                mark = OxmlElement("w:instrText")
                mark.set(qn("xml:space"), "preserve")
                mark.text = text
            run._element.append(mark)
        run.font.size = Pt(12)


def _borders(table) -> None:
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        for attribute, value in (("w:val", "single"), ("w:sz", "4"), ("w:space", "0"), ("w:color", "000000")):
            element.set(qn(attribute), value)
        borders.append(element)
    table._tbl.tblPr.append(borders)


def _add_table(document, table: Table) -> None:
    columns = max(len(row) for row in table.rows)
    grid = document.add_table(rows=0, cols=columns)
    grid.autofit = False
    _borders(grid)
    widths = [Cm(CONTENT_WIDTH_CM * share) for share in COLUMN_SHARE[:columns]]
    for column, width in zip(grid.columns, widths):  # LibreOffice reads the grid, Word reads the cells
        column.width = width
    for index, row in enumerate(table.rows):
        cells = grid.add_row().cells
        for position, (cell, text) in enumerate(zip(cells, row)):
            if position < len(widths):
                cell.width = widths[position]
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = CELL_SPACE_AFTER
            paragraph.paragraph_format.line_spacing = 1.15
            paragraph.paragraph_format.keep_with_next = True  # the table stays with the signature below it
            run = paragraph.add_run(text)
            run.bold = index == 0
            _style_run(run)
    spacer = document.add_paragraph()  # air between the table and what follows
    spacer.paragraph_format.space_after = SPACE_AFTER
    spacer.paragraph_format.keep_with_next = True


def _clear_body(document) -> None:
    body = document.element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def _add_paragraph(document, block: Paragraph) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = ALIGNMENTS.get(block.align, WD_ALIGN_PARAGRAPH.JUSTIFY)
    spacing = paragraph.paragraph_format
    spacing.line_spacing = LINE_SPACING
    spacing.space_before = Pt(0)
    spacing.space_after = Pt(block.after_pt) if block.after_pt is not None else SPACE_AFTER
    spacing.keep_with_next = block.keep_with_next
    spacing.page_break_before = block.page_break_before
    spacing.widow_control = True
    if block.first_indent_cm:
        spacing.first_line_indent = Cm(block.first_indent_cm)
    if block.left_indent_cm:
        spacing.left_indent = Cm(block.left_indent_cm)
    if block.tab_right:
        spacing.tab_stops.add_tab_stop(Cm(CONTENT_WIDTH_CM), WD_TAB_ALIGNMENT.RIGHT)
    run = paragraph.add_run(block.text)
    run.bold = block.bold or None
    run.underline = block.underline or None
    _style_run(run)


def build_docx(template_docx: Path, blocks: list[Block]) -> bytes:
    """The template's body text is replaced; its styles, headers and footers are kept. The page is set to A4."""
    document = Document(str(template_docx))
    _clear_body(document)
    _a4_page(document)
    _page_numbers(document)
    for block in style_blocks(blocks):
        if isinstance(block, Table):
            _add_table(document, block)
        else:
            _add_paragraph(document, block)
    buffer = io.BytesIO()
    document.save(buffer)
    data = buffer.getvalue()
    check_docx(data)  # never hand out a file that Word cannot open as a plain DOCX
    return data


__all__ = ["build_docx", "Paragraph", "Table"]
