import json
from typing import List, Optional

from app.db.connection import db
from app.db.documents_repo import delete_derived, save_pages, update_version
from app.pipeline.blank_pages import BLANK_REASON, native_page_is_blank
from app.pipeline.context import JobContext
from app.pipeline.errors import EarlyFinish
from app.pipeline.glyph_codes import SymbolFont, decoded_blocks
from app.pipeline.glyph_learning import learn_symbol_font
from app.pipeline.identity_documents import ID_REASON, looks_like_identity_card
from app.pipeline.legacy_tamil import apply_encoding, choose_document_encoding, convert_legacy_tamil
from app.pipeline.photo_pages import PHOTO_REASON, is_photo_page, page_pictures, photo_boxes, save_photo_crop
from app.pipeline.script_sanity import check_script_sanity
from app.pipeline.text_quality import UNDECODED_MARK, assess

MIN_LETTERS_FOR_NATIVE_PAGE = 25
DEFAULT_OCR_DPI = 300
CONVERTED_PREFIX = "CONVERTED"
QUALITY_PREFIX = "TEXT_QUALITY"
MIN_MIXED_WORDS = 3  # words mixing Tamil letters with symbols that mark a page as symbol-font text
MAX_PAGES_TO_LEARN_FROM = 80
MIN_SYMBOL_COVERAGE = 0.9  # a learned symbol font is trusted only if it explains this share of the symbols
MIN_SYMBOL_AGREEMENT = 0.6  # ... and its decoded words match the independent OCR reading this often


def is_poor_text(text: str) -> bool:
    if sum(c.isalpha() for c in text) < MIN_LETTERS_FOR_NATIVE_PAGE:
        return True
    return (text.count("�") + text.count("(cid:")) / max(len(text), 1) > 0.05


def needs_repair(text: str) -> bool:
    """Native text that is present but unreadable (old-font Tamil, broken encoding). Merely doubtful text is kept."""
    return assess(text).verdict == "garbled" or check_script_sanity(text) is not None


def read_pdf_page(page, number: int, symbols: Optional[SymbolFont] = None) -> dict:
    """The page's own text layer and its block positions, before any quality decision.

    With `symbols` (a learned symbol font) the stray symbols are decoded back into Tamil while reading.
    """
    if symbols is not None:
        blocks = decoded_blocks(page, symbols)
    else:
        blocks = []
        for x0, y0, x1, y1, text, _no, kind in page.get_text("blocks"):
            if kind == 1:
                blocks.append({"kind": "image", "bbox": [x0, y0, x1, y1], "text": ""})
            elif text.strip():
                blocks.append({"kind": "text", "bbox": [x0, y0, x1, y1], "text": text.strip()})
    texts = [b["text"] for b in blocks if b["kind"] == "text"]
    pictures = page_pictures(page)
    return {"number": number, "blocks": blocks, "text": "\n\n".join(texts), "decoded": symbols is not None,
            "width": page.rect.width, "height": page.rect.height, "pictures": pictures,
            "blank": native_page_is_blank("\n".join(texts), pictures, len(page.get_drawings()))}


def learn_page_symbols(document, raws: List[dict]) -> Optional[SymbolFont]:
    """If pages show the mark of a symbol-font PDF, learn what its symbols mean; trusted only if it checks out."""
    suspects = [r["number"] - 1 for r in raws if assess(r["text"]).mixed_tokens >= MIN_MIXED_WORDS]
    if not suspects:
        return None
    learned = learn_symbol_font(document, suspects[:MAX_PAGES_TO_LEARN_FROM])
    trusted = learned and learned.coverage >= MIN_SYMBOL_COVERAGE and learned.agreement >= MIN_SYMBOL_AGREEMENT
    return learned if trusted else None


def decoded_reason(text: str) -> str:
    left = text.count(UNDECODED_MARK)
    note = f" ({left} character(s) could not be decoded and are marked {UNDECODED_MARK})" if left else ""
    return f"{CONVERTED_PREFIX}: Tamil symbol font decoded using meanings learned from this file{note}"


def quality_reason(text: str) -> str:
    quality = assess(text)
    return f"{QUALITY_PREFIX}: " + ("; ".join(quality.reasons) or check_script_sanity(text) or "unreadable text")


def pdf_page_record(raw: dict, encoding: Optional[str]) -> dict:
    """Decide how this page is read: its own text, its text converted from an old font, or OCR."""
    text, blocks, reason, converted_encoding = raw["text"], raw["blocks"], None, None
    needs_ocr = is_poor_text(text)
    if raw.get("decoded") and not needs_repair(text):
        reason = decoded_reason(text)  # a symbol-font page whose meanings were learned from the file itself
    elif needs_repair(text):  # even a short title page: its text layer converts exactly, OCR could not read the font
        converted = convert_legacy_tamil(text, encoding)
        if converted:
            blocks = [{**b, "text": apply_encoding(b["text"], converted.encoding)} if b["kind"] == "text" else b
                      for b in blocks]
            text = "\n\n".join(b["text"] for b in blocks if b["kind"] == "text")
            converted_encoding = converted.encoding  # the layout step needs it for table cells
            needs_ocr = False
            reason = f"{CONVERTED_PREFIX}: old-style Tamil font ({converted.encoding}) changed to Unicode"
        elif not needs_ocr:
            reason, needs_ocr = quality_reason(text), True  # unreadable as it is: try OCR instead
    held = not needs_ocr and looks_like_identity_card(text)  # a PDF of an ID card: held for review, not indexed
    return {
        "page_number": raw["number"],
        "extraction_method": "ocr" if needs_ocr else "native_text",
        "ocr_status": "NEEDS_REVIEW" if held else None,
        "text": "" if needs_ocr else text,
        "raw_blocks": {"width": raw["width"], "height": raw["height"], "blocks": blocks,
                       "pictures": raw.get("pictures", []), "converted_encoding": converted_encoding},
        "review_reason": ID_REASON if held else reason,
        "needs_ocr": needs_ocr,
    }


def set_aside_photo_pages(document, raws: List[dict], records: List[dict], rel_path: str) -> int:
    """Pages that are only a photo: cut the picture into the Images tab, store no text, never OCR a face."""
    count = 0
    for raw, record in zip(raws, records):
        width, height = raw["width"], raw["height"]
        if not is_photo_page(raw["text"], raw["pictures"], width, height):
            continue
        boxes = photo_boxes(raw["pictures"], width, height)
        name = save_photo_crop(document[raw["number"] - 1], boxes, rel_path, raw["number"])
        record.update(extraction_method="native_text", ocr_status="REJECTED", text="", needs_ocr=False,
                      review_reason=f"{PHOTO_REASON} {name}",
                      raw_blocks={"width": width, "height": height, "blocks": [], "pictures": [],
                                  "converted_encoding": None})
        count += 1
    return count


def set_aside_blank_pages(raws: List[dict], records: List[dict]) -> int:
    """Empty pages are skipped (not sent to OCR, not flagged for review)."""
    count = 0
    for raw, record in zip(raws, records):
        if raw.get("blank"):
            record.update(extraction_method="native_text", ocr_status="REJECTED", text="", needs_ocr=False,
                          review_reason=BLANK_REASON)
            count += 1
    return count


def text_page_record(item: dict, number: int, encoding: Optional[str]) -> dict:
    text = item["text"]
    reason, status = None, None
    if needs_repair(text):
        converted = convert_legacy_tamil(text, encoding)
        if converted:
            text = converted.text
            reason = f"{CONVERTED_PREFIX}: old-style Tamil font ({converted.encoding}) changed to Unicode"
        else:  # there is no OCR to fall back on for plain text, so hold the page back for a person
            reason, status = quality_reason(text), "NEEDS_REVIEW"
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    kind = "table" if item.get("layout_type") == "table" else "text"
    return {
        "page_number": number,
        "extraction_method": "native_text",
        "text": text,
        "layout_type": item.get("layout_type"),
        "raw_blocks": {"blocks": [{"kind": kind, "text": p} for p in paragraphs]},
        "review_reason": reason,
        "ocr_status": status,
        "needs_ocr": False,
    }


def document_encoding(texts: List[str]) -> Optional[str]:
    """One old-style font per document: chosen from the pages that need repair."""
    return choose_document_encoding([t for t in texts if needs_repair(t)])


def extract(ctx: JobContext) -> None:
    photo_pages = blank_pages = 0
    if ctx.meta["normalized_kind"] == "pages":
        with open(ctx.meta["pages_json"], encoding="utf-8") as handle:
            items = json.load(handle)
        encoding = document_encoding([item["text"] for item in items])
        records = [text_page_record(item, i + 1, encoding) for i, item in enumerate(items)]
    else:
        import fitz

        with fitz.open(ctx.normalized_pdf) as document:
            raws = [read_pdf_page(page, i + 1) for i, page in enumerate(document)]
            symbols = learn_page_symbols(document, raws)
            if symbols:  # read the whole file again with the symbol font decoded
                raws = [read_pdf_page(page, i + 1, symbols) for i, page in enumerate(document)]
            ctx.meta["symbol_font"] = symbols.to_json() if symbols else None  # the layout step decodes table cells with it
            ctx.save_meta()
            encoding = document_encoding([raw["text"] for raw in raws])
            records = [pdf_page_record(raw, encoding) for raw in raws]
            # must run while the PDF is still open: it cuts the photo out of the page
            photo_pages = set_aside_photo_pages(document, raws, records, ctx.meta.get("rel_path") or "file")
        blank_pages = set_aside_blank_pages(raws, records)
    with db() as conn:
        delete_derived(conn, ctx.version_id)
        save_pages(conn, ctx.version_id, records)
        update_version(conn, ctx.version_id, page_count=len(records))
    scanned = sum(1 for r in records if r["needs_ocr"])
    converted = sum(1 for r in records if (r.get("review_reason") or "").startswith(CONVERTED_PREFIX))
    unreadable = sum(1 for r in records if (r.get("review_reason") or "").startswith(QUALITY_PREFIX))
    ctx.info("EXTRACTING", f"{len(records)} pages: {len(records) - scanned} native text, {scanned} need OCR"
                           + (f"; {converted} converted from old-style Tamil font ({encoding})" if converted else "")
                           + (f"; {unreadable} unreadable as extracted" if unreadable else "")
                           + (f"; {photo_pages} photo-only page(s) sent to the Images tab" if photo_pages else "")
                           + (f"; {blank_pages} blank page(s) skipped" if blank_pages else ""))
    if photo_pages and photo_pages == len(records):  # nothing but pictures: there is no text to index at all
        raise EarlyFinish("COMPLETED_WITH_WARNINGS", "the file holds only pictures; they are in the Images tab "
                          "for you to approve or reject", "processed/_photo_only")
