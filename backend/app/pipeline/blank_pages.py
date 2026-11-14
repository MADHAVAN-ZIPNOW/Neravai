"""Blank pages (a page break in a Word file, an empty scan) hold nothing to read, so they are skipped, not flagged.

Before this, OCR found nothing on them and they landed in review as "OCR failed", which wasted a person's time.
"""
BLANK_REASON = "BLANK_PAGE: nothing is printed on this page, so it was skipped"
MAX_DARK_SHARE = 0.001  # under 0.1% dark pixels is an empty sheet (specks of scanner dust)
DARK_BELOW = 200
CHECK_DPI = 60


def native_page_is_blank(text: str, pictures: list, drawing_count: int) -> bool:
    """No text, no picture and no drawn line or box at all."""
    return not text.strip() and not pictures and drawing_count == 0


def render_is_blank(pdf_path: str, page_number: int) -> bool:
    """A scanned page that looks white when drawn: used when OCR found no text."""
    import fitz
    import numpy as np

    from app.pipeline.pdf_lock import PDF_LOCK

    with PDF_LOCK, fitz.open(pdf_path) as document:  # called while OCR threads render pages: share their lock
        pixmap = document[page_number - 1].get_pixmap(dpi=CHECK_DPI, colorspace=fitz.csGRAY)
        gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width).copy()
    return float((gray < DARK_BELOW).mean()) < MAX_DARK_SHARE
