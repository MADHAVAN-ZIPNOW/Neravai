"""Reading a PDF's text for the project chat, in memory (the desktop app reads the file itself and sends its bytes).

Text comes page by page with "--- Page n ---" markers so Claude can quote and cite pages, and `pages` ("3", "2-5", "1,4-6") reads only some of
a long file.

A page with no text layer (a scan), or whose text layer is garbled (old Tamil fonts), is read by OCR with the same engine as the document
pipeline (English + Tamil). OCR is slow, so at most MAX_OCR_PAGES pages are read per request; the others are named so Claude can ask for
them with `pages`. An OCR page is marked with its confidence so the answer can warn about mistakes.
"""
import os
import tempfile
from typing import Callable, List, Optional, Tuple

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES_SCANNED = 300
MAX_OCR_PAGES = 8
OCR_DPI = 300
LOW_CONFIDENCE = 0.70

OcrFn = Callable[[str, int], Optional[Tuple[str, float]]]  # (PDF file path, 1-based page) -> (text, confidence 0..1)
GarbledFn = Callable[[str], bool]
ProgressFn = Callable[[str], None]  # told before each slow step, e.g. "Reading page 3 of 8 with OCR…"


class PdfError(Exception):
    """A problem the AI can be told about (the message is safe to show)."""


def parse_pages(spec: Optional[str], total: int) -> List[int]:
    """0-based page numbers for a 1-based spec; everything when the spec is empty. Raises PdfError for a spec that selects nothing."""
    if not spec or not spec.strip():
        return list(range(total))
    chosen: List[int] = []
    for part in spec.replace(" ", "").split(","):
        try:
            low, _, high = part.partition("-")
            first, last = int(low), int(high or low)
        except ValueError:
            raise PdfError("pages must look like 3, 2-5 or 1,4-6.") from None
        chosen.extend(n - 1 for n in range(max(first, 1), min(last, total) + 1))
    pages = sorted(set(chosen))
    if not pages:
        raise PdfError(f"The file has {total} pages; none of the pages you asked for exist.")
    return pages


def engine_ocr(path: str, number: int) -> Optional[Tuple[str, float]]:
    """The document pipeline's OCR for one page (retries with more detail and a Tamil-only reading when the first read is weak)."""
    from app.pipeline.ocr_engine import ocr_page

    result = ocr_page(path, number, OCR_DPI)
    return (result.text, result.confidence) if result else None


def engine_garbled(text: str) -> bool:
    """True for a text layer that is not real text, such as Tamil in an old font that copies out as symbols."""
    from app.pipeline.text_quality import assess

    return assess(text).verdict == "garbled"


def read_text(data: bytes, pages: Optional[str] = None, limit: int = 60000, ocr: Optional[OcrFn] = None,
              garbled: Optional[GarbledFn] = None, progress: Optional[ProgressFn] = None) -> str:
    import fitz  # PyMuPDF

    if len(data) > MAX_PDF_BYTES:
        raise PdfError("The PDF is larger than 10 MB.")
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001 - damaged or not a PDF
        raise PdfError("This is not a readable PDF.") from None
    with document:
        if document.needs_pass:
            raise PdfError("This PDF is password protected.")
        total = document.page_count
        wanted = parse_pages(pages, total)[:MAX_PAGES_SCANNED]
        out: List[str] = [f"(PDF, {total} pages)"]
        size, stopped_at, found_text = len(out[0]), None, False
        ocr_used, ocr_tried, ocr_missing, unread = 0, False, False, []
        folder = tempfile.TemporaryDirectory() if ocr else None
        pdf_path = None
        try:
            for number in wanted:
                text = document[number].get_text("text").strip()
                mark = ""
                if ocr and (not text or (garbled is not None and len(text) >= 20 and garbled(text))):
                    if ocr_used >= MAX_OCR_PAGES:
                        unread.append(number + 1)
                        text, mark = "", " (scanned; not read yet)"
                    else:
                        ocr_used += 1
                        ocr_tried = True
                        if progress:
                            progress(f"Reading page {number + 1} of {total} with OCR…")
                        if pdf_path is None:
                            pdf_path = os.path.join(folder.name, "file.pdf")
                            with open(pdf_path, "wb") as handle:
                                handle.write(data)
                        try:
                            result = ocr(pdf_path, number + 1)
                        except ImportError:
                            result, ocr_missing = None, True
                        except Exception:  # noqa: BLE001 - one page failing must not lose the others
                            result = None
                        if result and result[0].strip():
                            text = result[0].strip()
                            weak = "; may contain mistakes" if result[1] < LOW_CONFIDENCE else ""
                            mark = f" (read by OCR, confidence {round(result[1] * 100)}%{weak})"
                        else:
                            text = ""  # a garbled text layer is not passed on as if it were text
                found_text = found_text or bool(text)
                block = f"--- Page {number + 1} ---{mark}\n{text}" if text else f"--- Page {number + 1} ---{mark or ' (no text)'}"
                if size + len(block) > limit and len(out) > 1:
                    stopped_at = number + 1
                    break
                out.append(block if size + len(block) <= limit else block[: max(0, limit - size)])
                size += len(block)
        finally:
            if folder is not None:
                folder.cleanup()
    if unread:
        shown = ", ".join(str(n) for n in unread[:20])
        out.append(f"… (pages {shown} are scanned and were not read: OCR reads up to {MAX_OCR_PAGES} pages per request; ask for them with pages)")
    if not found_text:
        if unread:
            return "\n".join(out)
        if ocr_missing:
            return "(This PDF has no text layer, and OCR is not available on this server. Ask the user to type or attach the text.)"
        if ocr_tried:
            return "(No readable text was found in this PDF, even with OCR. Ask the user for a clearer copy.)"
        return "(This PDF has no text layer: it is probably scanned pictures. It cannot be read here; ask the user to type or attach the text.)"
    if stopped_at:
        out.append(f"… (cut before page {stopped_at}; read the rest with pages: \"{stopped_at}-{min(total, stopped_at + 9)}\")")
    return "\n".join(out)
