import hashlib
import re

from app.db.connection import db
from app.db.documents_repo import find_version_by_text_hash, load_pages, update_page, update_version
from app.pipeline.context import JobContext
from app.pipeline.errors import EarlyFinish
from app.pipeline.text_clean import clean_page_text, find_repeated_lines

EXCLUDED_STATUSES = ("NEEDS_REVIEW", "OCR_FAILED", "REJECTED")


def clean_blocks(raw: dict, repeated: set) -> dict:
    cleaned = []
    for block in (raw or {}).get("blocks", []):
        if block.get("kind") != "text":
            cleaned.append(block)
            continue
        text = clean_page_text(block["text"], repeated)
        if text:
            cleaned.append({**block, "text": text})
    return {**(raw or {}), "blocks": cleaned}


def text_fingerprint(texts: list) -> str:
    """Whitespace/punctuation-insensitive hash, so a .pdf and .docx of one document match."""
    letters = re.sub(r"[\W_]+", "", "".join(texts).lower())
    return hashlib.sha256(letters.encode("utf-8")).hexdigest()


def clean(ctx: JobContext) -> None:
    with db() as conn:
        pages = load_pages(conn, ctx.version_id)
    repeated = find_repeated_lines([p["text"] or "" for p in pages])
    included_texts = []
    with db() as conn:
        for page in pages:
            text = clean_page_text(page["text"] or "", repeated)
            update_page(conn, ctx.version_id, page["page_number"], text=text,
                        raw_blocks=clean_blocks(page["raw_blocks"], repeated))
            if page["ocr_status"] not in EXCLUDED_STATUSES:
                included_texts.append(text)
    fingerprint = text_fingerprint(included_texts)
    with db() as conn:
        update_version(conn, ctx.version_id, text_hash=fingerprint)
        twin = find_version_by_text_hash(conn, fingerprint, ctx.version_id) if any(included_texts) else None
        if twin and twin["document_id"] != ctx.document_id:
            update_version(conn, ctx.version_id, alternate_of_version_id=twin["id"], version_status="ARCHIVED")
            raise EarlyFinish(
                "COMPLETED_WITH_WARNINGS",
                f"same text already indexed as '{twin['file_name']}' (alternate format); not embedded again",
                "processed/_duplicates",
            )
    ctx.info("CLEANING", f"cleaned {len(pages)} pages; removed {len(repeated)} repeated header/footer pattern(s)")
