"""Reading and editing Word (.docx) files for the project chat, in memory (the desktop app reads and writes the file itself).

- read_text: the text of the body and its tables, in order (one paragraph per line; a table row is its cells joined with " | ").
- replace_once: replaces ONE exact piece of text inside ONE paragraph and keeps the formatting of everything else. When the old text
  runs across several differently formatted runs, the new text takes the format of the first run it touches.
- new_document: a new file from plain text (a line starting with "# " is a heading).
Text inside text boxes, footnotes and hyperlinks is not reached; the caller is told when nothing matched.
"""
import io
import zipfile
from typing import Iterator, List

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

MAX_DOCX_BYTES = 10 * 1024 * 1024


class DocxError(Exception):
    """A problem the AI can be told about (the message is safe to show)."""


def open_document(data: bytes):
    if len(data) > MAX_DOCX_BYTES:
        raise DocxError("The Word file is larger than 10 MB.")
    try:
        return Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise DocxError("This is not a valid .docx file (it may be an old .doc, damaged, or password protected).") from None


def _blocks(parent) -> Iterator[object]:
    """Paragraphs and tables of a document / cell, in the order they appear."""
    element = parent._tc if hasattr(parent, "_tc") else parent.element.body
    for child in element.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, parent)
        elif tag == "tbl":
            yield Table(child, parent)


def _run_text(paragraph: Paragraph) -> str:
    return "".join(run.text for run in paragraph.runs)


def read_text(data: bytes) -> str:
    document = open_document(data)
    lines: List[str] = []

    def walk(parent) -> None:
        for block in _blocks(parent):
            if isinstance(block, Paragraph):
                lines.append(block.text)
            else:
                for row in block.rows:
                    seen, cells = set(), []
                    for cell in row.cells:  # merged cells repeat: show each once
                        if id(cell._tc) not in seen:
                            seen.add(id(cell._tc))
                            cells.append(" ".join(p.text for p in cell.paragraphs).strip())
                    lines.append(" | ".join(cells))

    walk(document)
    return "\n".join(lines)


def _all_paragraphs(document) -> Iterator[Paragraph]:
    """Every paragraph that can be edited: body, tables (nested too), headers and footers."""
    def in_parent(parent) -> Iterator[Paragraph]:
        for block in _blocks(parent):
            if isinstance(block, Paragraph):
                yield block
            else:
                for row in block.rows:
                    done = set()
                    for cell in row.cells:
                        if id(cell._tc) not in done:
                            done.add(id(cell._tc))
                            yield from in_parent(cell)

    yield from in_parent(document)
    for section in document.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                yield paragraph


def replace_once(data: bytes, old: str, new: str) -> bytes:
    if not old:
        raise DocxError("old_string is empty.")
    if "\n" in old or "\r" in old:
        raise DocxError("old_string must be inside one paragraph (no line breaks). Make one edit per paragraph.")
    document = open_document(data)
    hits = [(p, _run_text(p).find(old)) for p in _all_paragraphs(document)]
    hits = [(p, i) for p, i in hits if i >= 0]
    total = sum(_run_text(p).count(old) for p, _ in hits)
    if total == 0:
        raise DocxError("old_string was not found. Read the file again and copy the text exactly as it is written (one paragraph).")
    if total > 1:
        raise DocxError(f"old_string appears {total} times. Include more surrounding text so it matches once.")
    paragraph, start = hits[0]
    end = start + len(old)
    position = 0
    first = True
    for run in paragraph.runs:
        text = run.text
        run_start, run_end = position, position + len(text)
        position = run_end
        if run_end <= start or run_start >= end:
            continue
        keep_before = text[: max(0, start - run_start)]
        keep_after = text[max(0, end - run_start):]
        run.text = keep_before + (new if first else "") + keep_after
        first = False
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def new_document(text: str) -> bytes:
    document = Document()
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("# "):
            document.add_heading(line[2:].strip(), level=1)
        else:
            document.add_paragraph(line)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
