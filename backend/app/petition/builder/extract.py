"""Reads an uploaded petition (DOCX or PDF) into paragraphs. It borrows the old-Tamil-font and OCR helpers from the
ingestion code, but never starts an ingestion job, uses no queue and writes nothing to the ingestion tables.
Headers, footers and text boxes are not read, so a firm's letterhead never reaches a template."""
import io
import os
import re
import tempfile
import zipfile
from typing import Optional

from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.textutil import clean

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 80
OCR_DPI = 300


class UnsupportedFile(Exception):
    """The file is not a readable PDF or DOCX."""


def detect_kind(data: bytes) -> str:
    """'pdf' or 'docx' from the file's own bytes, never from its name."""
    if not data or len(data) > MAX_BYTES:
        raise UnsupportedFile(f"The file must be between 1 byte and {MAX_BYTES // (1024 * 1024)} MB.")
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile as exc:
            raise UnsupportedFile("The file is damaged.") from exc
        if "word/document.xml" in names:
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise UnsupportedFile("Files with macros are not accepted.")
            return "docx"
    raise UnsupportedFile("Only PDF and DOCX files are accepted. Save an older .doc file as DOCX first.")


def _docx_paras(data: bytes) -> ExtractedDocument:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(io.BytesIO(data))
    paras: list[Para] = []
    page = 1
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, document)
            xml = child.xml
            if 'w:pageBreakBefore' in xml and paras:
                page += 1
            text = clean(paragraph.text)
            if text:
                paras.append(Para(text, page, paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER))
            if 'w:br w:type="page"' in xml or "lastRenderedPageBreak" in xml:
                page += 1
        elif child.tag == qn("w:tbl"):
            for row in Table(child, document).rows:
                cells = list(dict.fromkeys(clean(c.text) for c in row.cells))
                if any(cells):
                    paras.append(Para(" | ".join(cells), page, False, table=True))
    return ExtractedDocument(paras, page, "docx")


def _ocr_page(pdf_bytes: bytes, number: int) -> Optional[str]:
    from app.pipeline.ocr_engine import ocr_page

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "page.pdf")
        with open(path, "wb") as handle:
            handle.write(pdf_bytes)
        result = ocr_page(path, number, OCR_DPI)
    return result.text if result else None


NEW_PARAGRAPH = re.compile(r"^\s*(?:\(?\d{1,3}[.)]\s|[IVX]{1,5}[.)]\s|\(?[a-z][.)]\s|[-•*]\s)")
SENTENCE_END = re.compile(r"[.:;?!]\s*$|:-\s*$")
ROLE_END = re.compile(r"(?i:\b(?:petitioners?|respondents?|appellants?)\s*$)|(?:மனுதாரர்|எதிர்மனுதாரர்)\s*$")  # a party line ends here


def _starts_paragraph(text: str) -> bool:
    """A numbered clause, a roman heading, a bullet, or a short all-capitals heading always begins a new paragraph."""
    stripped = text.strip()
    if NEW_PARAGRAPH.match(stripped):
        return True
    letters = [c for c in stripped if c.isalpha() and c.isascii()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.85 * len(letters) and len(stripped.split()) <= 20


def _page_paragraphs(blocks: list[dict], width: float, page: int) -> list[Para]:
    """PDF readers often give one block per printed line. Lines are joined back into paragraphs: a line continues the
    previous one unless it starts a numbered clause or heading, the previous line ended a sentence and was short, or
    one of them is centred. Centred means centred inside the text area, not just full width."""
    lines = [b for b in blocks if b["kind"] == "text" and b["text"].strip()]
    if not lines:
        return []
    left, right = min(b["bbox"][0] for b in lines), max(b["bbox"][2] for b in lines)
    area = max(right - left, 1.0)
    out: list[tuple[str, bool, float]] = []  # text, centred, width of the last line
    for block in lines:
        x0, _y0, x1, _y1 = block["bbox"]
        centred = abs((x0 + x1) / 2 - (left + right) / 2) < width * 0.03 and (x0 - left) > area * 0.06
        for piece in block["text"].split("\n"):  # a block can hold several printed lines
            text = " ".join(clean(piece).split())
            if not text:
                continue
            if out:
                prev_text, prev_centred, prev_width = out[-1]
                short_end = ROLE_END.search(prev_text) or (SENTENCE_END.search(prev_text) and prev_width < area * 0.85)
                if prev_centred == centred and not centred and not _starts_paragraph(text) and not short_end:
                    out[-1] = (f"{prev_text} {text}", centred, x1 - x0)
                    continue
            out.append((text, centred, x1 - x0))
    return [Para(text, page, centred) for text, centred, _ in out]


def _pdf_paras(data: bytes) -> ExtractedDocument:
    import fitz

    from app.pipeline.extract_stage import document_encoding, learn_page_symbols, pdf_page_record, read_pdf_page

    warnings: list[str] = []
    with fitz.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise UnsupportedFile("The PDF is password protected.")
        if document.page_count > MAX_PAGES:
            raise UnsupportedFile(f"The PDF has more than {MAX_PAGES} pages.")
        raws = [read_pdf_page(page, i + 1) for i, page in enumerate(document)]
        symbols = learn_page_symbols(document, raws)
        if symbols:
            raws = [read_pdf_page(page, i + 1, symbols) for i, page in enumerate(document)]
        encoding = document_encoding([raw["text"] for raw in raws])
        records = [pdf_page_record(raw, encoding) for raw in raws]
        paras: list[Para] = []
        scanned = 0
        for raw, record in zip(raws, records):
            if record["needs_ocr"]:
                scanned += 1
                text = _ocr_page(data, record["page_number"])
                paras += [Para(clean(t), record["page_number"]) for t in (text or "").split("\n\n") if clean(t)]
                continue
            paras += _page_paragraphs(record["raw_blocks"]["blocks"], record["raw_blocks"]["width"], record["page_number"])
        count = document.page_count
    if scanned:
        warnings.append(f"{scanned} page(s) were read by OCR; check the text carefully.")
    return ExtractedDocument(paras, count, "pdf_ocr" if scanned == count else "pdf_mixed" if scanned else "pdf_text", warnings)


def extract(data: bytes) -> ExtractedDocument:
    """Raises UnsupportedFile for anything that is not a plain, readable PDF or DOCX."""
    kind = detect_kind(data)
    result = _docx_paras(data) if kind == "docx" else _pdf_paras(data)
    letters = sum(c.isalpha() for p in result.paras for c in p.text)
    if letters < 200:
        raise UnsupportedFile("Very little text could be read from the file; it may be a scan of poor quality.")
    return result
