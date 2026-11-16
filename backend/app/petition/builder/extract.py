"""Reads an uploaded petition (PDF, DOCX, DOC, RTF, ODT, plain text or a picture) into paragraphs. It borrows the
old-Tamil-font and OCR helpers from the ingestion code, but never starts an ingestion job, uses no queue and writes
nothing to the ingestion tables. Headers, footers and text boxes are not read, so a firm's letterhead never reaches a
template. The kind of file is found from its own bytes, never from its name."""
import codecs
import io
import os
import re
import tempfile
import zipfile
from typing import Optional

from app.petition.builder.convert import UnsupportedFile, image_extension, image_to_pdf, to_docx
from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.textutil import clean

MAX_BYTES = 150 * 1024 * 1024
MAX_PAGES = 300  # a 150 MB scan is long; OCR time, not this number, is the real limit
OCR_DPI = 300
OLE2_HEADER = bytes.fromhex("D0CF11E0A1B11AE1")  # old Word, Excel and PowerPoint files all start like this
MIN_TEXT_BYTES = 20  # a plain-text file shorter than this cannot be a petition
TEXT_SAMPLE_BYTES = 65536
CONVERTED_KINDS = ("doc", "rtf", "odt")
ODT_MIME = b"application/vnd.oasis.opendocument.text"

# The single list of accepted formats: the upload check, the API and the upload screen all read it.
SUPPORTED_FORMATS: list[dict] = [
    {"kind": "pdf", "label": "PDF", "extensions": [".pdf"]},
    {"kind": "docx", "label": "Word (DOCX)", "extensions": [".docx"]},
    {"kind": "doc", "label": "Word 97-2003 (DOC)", "extensions": [".doc"]},
    {"kind": "rtf", "label": "Rich Text (RTF)", "extensions": [".rtf"]},
    {"kind": "odt", "label": "OpenDocument text (ODT)", "extensions": [".odt"]},
    {"kind": "txt", "label": "Plain text", "extensions": [".txt"]},
    {"kind": "image", "label": "Picture (scan or photo)", "extensions": [".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"]},
]
ACCEPTED = "PDF, Word (DOCX or DOC), RTF, ODT, plain text, or a picture (JPG, PNG, TIFF, BMP, WEBP)"


def _macros_refused() -> UnsupportedFile:
    return UnsupportedFile("Files with macros are not accepted.")


MAX_UNPACKED_DOCUMENT_BYTES = 600 * 1024 * 1024  # a Word or ODT file is a ZIP inside: a small file must not unpack to gigabytes


def _zip_kind(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            mimetype = archive.open("mimetype").read(60) if "mimetype" in names else b""
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise UnsupportedFile("The file is damaged.") from exc
    if unpacked > MAX_UNPACKED_DOCUMENT_BYTES:
        raise UnsupportedFile("The file unpacks to far more data than a petition holds and was refused.")
    if "word/document.xml" in names:
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise _macros_refused()
        return "docx"
    if mimetype.startswith(ODT_MIME) and "content.xml" in names:
        if any(n.startswith(("Basic/", "Scripts/")) for n in names):
            raise _macros_refused()
        return "odt"
    raise UnsupportedFile(f"This archive is not a petition file. Accepted: {ACCEPTED}.")


def _ole_kind(data: bytes) -> str:
    """An old Office file is accepted only if it holds a Word document and no macro project."""
    if "WordDocument".encode("utf-16-le") not in data:
        raise UnsupportedFile("This old Office file is not a Word document. Save it as DOCX or PDF first.")
    if "_VBA_PROJECT".encode("utf-16-le") in data:
        raise _macros_refused()
    return "doc"


def _text_encoding(data: bytes) -> Optional[str]:
    """'utf-8', 'utf-8-sig' or 'utf-16' if the bytes read as ordinary text (checked on the first 64 KB), else None."""
    if len(data) < MIN_TEXT_BYTES:
        return None
    sample = data[:TEXT_SAMPLE_BYTES]
    if data.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    elif b"\x00" in sample:
        return None
    else:
        encoding = "utf-8"
    try:
        text = codecs.getincrementaldecoder(encoding)().decode(sample, final=False)  # a cut-off last character is fine
    except UnicodeDecodeError:
        return None
    printable = sum(c.isprintable() or c in "\n\r\t" for c in text)
    return encoding if text and printable >= 0.95 * len(text) else None


def detect_kind(data: bytes) -> str:
    """'pdf', 'docx', 'doc', 'rtf', 'odt', 'txt' or 'image' from the file's own bytes, never from its name."""
    if not data or len(data) > MAX_BYTES:
        raise UnsupportedFile(f"The file must be between 1 byte and {MAX_BYTES // (1024 * 1024)} MB.")
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK"):
        return _zip_kind(data)
    if data.startswith(OLE2_HEADER):
        return _ole_kind(data)
    if data.startswith(b"{\\rtf"):
        return "rtf"
    if image_extension(data):
        return "image"
    if _text_encoding(data):
        return "txt"
    raise UnsupportedFile(f"This file type is not accepted. Accepted: {ACCEPTED}.")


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
            centred = paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
            for line in paragraph.text.split("\n"):  # soft line breaks (Shift+Enter) are separate lines, not one paragraph
                text = clean(line)
                if text:
                    paras.append(Para(text, page, centred))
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


def _txt_paras(data: bytes) -> ExtractedDocument:
    """Plain text: one paragraph per non-empty line (page 1, no layout to read)."""
    text = data.decode(_text_encoding(data) or "utf-8", errors="replace")
    paras = [Para(line, 1) for line in (clean(raw) for raw in text.splitlines()) if line]
    return ExtractedDocument(paras, 1, "txt")


def _image_paras(data: bytes) -> ExtractedDocument:
    """A scan or photo: made into a PDF (one page per frame) and read by OCR."""
    import fitz

    pdf = image_to_pdf(data)
    with fitz.open(stream=pdf, filetype="pdf") as document:
        count = document.page_count
    if count > MAX_PAGES:
        raise UnsupportedFile(f"The picture file has more than {MAX_PAGES} pages.")
    paras: list[Para] = []
    try:
        for number in range(1, count + 1):
            text = _ocr_page(pdf, number)
            paras += [Para(clean(t), number) for t in (text or "").split("\n\n") if clean(t)]
    except Exception as exc:  # noqa: BLE001 - the OCR engine can fail in several ways; the lawyer gets one clear message
        raise UnsupportedFile("The text in the picture could not be read. Upload a clearer scan, or a PDF or DOCX.") from exc
    return ExtractedDocument(paras, count, "image_ocr", [f"{count} page(s) were read by OCR; check the text carefully."])


def _converted_paras(data: bytes, kind: str) -> ExtractedDocument:
    """Old Word, RTF and ODT: converted to DOCX with LibreOffice, then read like any DOCX."""
    try:
        result = _docx_paras(to_docx(data, kind))
    except UnsupportedFile:
        raise
    except Exception as exc:  # noqa: BLE001 - a converted file that python-docx cannot open is still just "unreadable"
        raise UnsupportedFile(f"The {kind.upper()} file could not be read. Save it as DOCX or PDF and upload that.") from exc
    result.method = kind
    return result


def repair_old_tamil_font(document: ExtractedDocument) -> ExtractedDocument:
    """Many Tamil Word files were typed in an old font (Bamini, TSCII ...): the file holds English-looking letters such as
    'khtl;l' for a Tamil word, so names, the petition kind and every rule would read gibberish. The converter ingestion
    already uses turns only the legacy-looking words into Unicode Tamil; English, names and numbers stay exactly as they
    are. Nothing changes when no old font is found, or when the conversion is not clearly better."""
    from app.pipeline.legacy_tamil import apply_encoding, choose_document_encoding, convert_legacy_tamil

    pages: dict[int, list[str]] = {}
    for para in document.paras:
        pages.setdefault(para.page, []).append(para.text)
    page_texts = ["\n".join(lines) for lines in pages.values()]
    encoding = choose_document_encoding(page_texts)
    if not encoding or convert_legacy_tamil("\n".join(page_texts), encoding) is None:
        return document
    paras = [Para(apply_encoding(p.text, encoding), p.page, p.centered, p.table) for p in document.paras]
    warning = f"The file was typed in an old Tamil font ({encoding}); it was changed to Unicode. Check the Tamil text."
    return ExtractedDocument(paras, document.page_count, document.method, document.warnings + [warning])


def extract(data: bytes) -> ExtractedDocument:
    """Raises UnsupportedFile for anything that is not a readable petition file of an accepted kind."""
    kind = detect_kind(data)
    if kind == "docx":
        result = _docx_paras(data)
    elif kind in CONVERTED_KINDS:
        result = _converted_paras(data, kind)
    elif kind == "pdf":
        result = _pdf_paras(data)
    elif kind == "txt":
        result = _txt_paras(data)
    else:
        result = _image_paras(data)
    if kind in ("docx", "txt") or kind in CONVERTED_KINDS:
        result = repair_old_tamil_font(result)
    letters = sum(c.isalpha() for p in result.paras for c in p.text)
    if letters < 200:
        raise UnsupportedFile("Very little text could be read from the file; it may be a scan of poor quality.")
    return result
