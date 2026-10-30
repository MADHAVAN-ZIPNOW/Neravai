import json

from app.db.connection import db
from app.db.documents_repo import delete_derived, save_pages, update_version
from app.pipeline.context import JobContext
from app.pipeline.script_sanity import check_script_sanity

MIN_LETTERS_FOR_NATIVE_PAGE = 25
DEFAULT_OCR_DPI = 300


def is_poor_text(text: str) -> bool:
    if sum(c.isalpha() for c in text) < MIN_LETTERS_FOR_NATIVE_PAGE:
        return True
    return (text.count("�") + text.count("(cid:")) / max(len(text), 1) > 0.05


def pdf_page_record(page, number: int) -> dict:
    blocks, texts = [], []
    for x0, y0, x1, y1, text, _no, kind in page.get_text("blocks"):
        if kind == 1:
            blocks.append({"kind": "image", "bbox": [x0, y0, x1, y1], "text": ""})
            continue
        text = text.strip()
        if text:
            blocks.append({"kind": "text", "bbox": [x0, y0, x1, y1], "text": text})
            texts.append(text)
    page_text = "\n\n".join(texts)
    reason = None
    needs_ocr = is_poor_text(page_text)
    if not needs_ocr:
        reason = check_script_sanity(page_text)
        needs_ocr = reason is not None  # unreadable legacy-font text: try OCR instead
    return {
        "page_number": number,
        "extraction_method": "ocr" if needs_ocr else "native_text",
        "text": "" if needs_ocr else page_text,
        "raw_blocks": {"width": page.rect.width, "height": page.rect.height, "blocks": blocks},
        "review_reason": reason,
        "needs_ocr": needs_ocr,
    }


def text_page_record(item: dict, number: int) -> dict:
    paragraphs = [p.strip() for p in item["text"].split("\n\n") if p.strip()]
    kind = "table" if item.get("layout_type") == "table" else "text"
    return {
        "page_number": number,
        "extraction_method": "native_text",
        "text": item["text"],
        "layout_type": item.get("layout_type"),
        "raw_blocks": {"blocks": [{"kind": kind, "text": p} for p in paragraphs]},
        "needs_ocr": False,
    }


def extract(ctx: JobContext) -> None:
    if ctx.meta["normalized_kind"] == "pages":
        with open(ctx.meta["pages_json"], encoding="utf-8") as handle:
            records = [text_page_record(item, i + 1) for i, item in enumerate(json.load(handle))]
    else:
        import fitz

        with fitz.open(ctx.normalized_pdf) as document:
            records = [pdf_page_record(page, i + 1) for i, page in enumerate(document)]
    with db() as conn:
        delete_derived(conn, ctx.version_id)
        save_pages(conn, ctx.version_id, records)
        update_version(conn, ctx.version_id, page_count=len(records))
    scanned = sum(1 for r in records if r["needs_ocr"])
    flagged = sum(1 for r in records if r.get("review_reason"))
    ctx.info("EXTRACTING", f"{len(records)} pages: {len(records) - scanned} native text, {scanned} need OCR"
                           + (f" ({flagged} unreadable legacy-font text)" if flagged else ""))
