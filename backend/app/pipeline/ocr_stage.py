from concurrent.futures import ThreadPoolExecutor, as_completed

from app.core.config import settings
from app.pipeline.blank_pages import BLANK_REASON, render_is_blank
from app.db.connection import db
from app.db.documents_repo import load_pages, update_page
from app.db.jobs_repo import add_error
from app.pipeline.context import JobContext
from app.pipeline.extract_stage import DEFAULT_OCR_DPI, quality_reason
from app.pipeline.identity_documents import ID_REASON, looks_like_identity_card
from app.pipeline.ocr_engine import ocr_page
from app.pipeline.photo_pages import mask_boxes_for
from app.pipeline.script_sanity import check_script_sanity
from app.pipeline.text_quality import assess

ACCEPT_AT = 0.85
REVIEW_AT = 0.70


def run_ocr(ctx: JobContext) -> None:
    with db() as conn:
        targets = [p for p in load_pages(conn, ctx.version_id) if p["needs_ocr"]]
    if not targets:
        ctx.info("OCR_RUNNING", "no pages need OCR")
        return
    done = failed = 0
    with ThreadPoolExecutor(max_workers=settings.ocr_max_workers) as pool:
        futures = {
            pool.submit(ocr_page, ctx.normalized_pdf, p["page_number"], p["ocr_dpi"] or DEFAULT_OCR_DPI,
                        mask_boxes_for(p["raw_blocks"])): p
            for p in targets
        }
        for future in as_completed(futures):
            page = futures[future]
            result = future.result()
            with db() as conn:
                if (result is None or not result.text.strip()) and render_is_blank(ctx.normalized_pdf, page["page_number"]):
                    update_page(conn, ctx.version_id, page["page_number"], extraction_method="ocr",
                                ocr_status="REJECTED", ocr_confidence=0.0, text="", needs_ocr=False,
                                review_reason=BLANK_REASON)
                elif result is None or not result.text.strip():
                    update_page(conn, ctx.version_id, page["page_number"], extraction_method="ocr",
                                ocr_status="OCR_FAILED", ocr_confidence=0.0, text="", needs_ocr=False,
                                review_reason="OCR produced no readable text")
                    add_error(conn, ctx.job_id, ctx.version_id, "OCR_RUNNING", "OCR_FAILED",
                              "OCR failed after retry", page["page_number"])
                    failed += 1
                else:
                    update_page(
                        conn, ctx.version_id, page["page_number"], extraction_method="ocr", text=result.text,
                        ocr_confidence=round(result.confidence, 4), ocr_dpi=result.dpi, needs_ocr=False,
                        raw_blocks={"width": result.width, "height": result.height, "blocks": result.blocks},
                    )
            done += 1
            if done % 5 == 0 or done == len(targets):
                ctx.info("OCR_RUNNING", f"OCR {done}/{len(targets)} pages")
    if failed:
        ctx.warn("OCR_RUNNING", f"{failed} page(s) failed OCR")


def classify_confidence(confidence: float) -> tuple:
    if confidence >= ACCEPT_AT:
        return "ACCEPTED", None
    if confidence >= REVIEW_AT:
        return "REVIEW", f"OCR confidence {confidence:.2f} (accepted with review flag)"
    return "NEEDS_REVIEW", f"OCR confidence {confidence:.2f} is below {REVIEW_AT}"


def ocr_quality(ctx: JobContext) -> None:
    counts = {"ACCEPTED": 0, "REVIEW": 0, "NEEDS_REVIEW": 0, "OCR_FAILED": 0}
    with db() as conn:
        for page in load_pages(conn, ctx.version_id):
            status = page["ocr_status"]
            if page["extraction_method"] != "ocr" or status in ("APPROVED", "REJECTED", "OCR_FAILED"):
                counts["OCR_FAILED"] += status == "OCR_FAILED"
                continue
            new_status, reason = classify_confidence(page["ocr_confidence"] or 0.0)
            text = page["text"] or ""
            quality = assess(text)
            if quality.verdict == "garbled" or check_script_sanity(text):
                new_status, reason = "NEEDS_REVIEW", quality_reason(text)
            elif looks_like_identity_card(text):
                new_status, reason = "NEEDS_REVIEW", ID_REASON  # held back: personal ID must not be searchable
            update_page(conn, ctx.version_id, page["page_number"], ocr_status=new_status, review_reason=reason)
            counts[new_status] += 1
    ctx.info("OCR_QUALITY", f"OCR pages: {counts['ACCEPTED']} accepted, {counts['REVIEW']} review-flagged, "
                            f"{counts['NEEDS_REVIEW']} need review, {counts['OCR_FAILED']} failed")
    if counts["REVIEW"] or counts["NEEDS_REVIEW"]:
        ctx.set_job(status="OCR_REVIEW")
        ctx.warn("OCR_QUALITY", f"{counts['REVIEW'] + counts['NEEDS_REVIEW']} OCR page(s) flagged for review")
