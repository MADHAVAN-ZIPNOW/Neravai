import fitz

from app.pipeline.blank_pages import native_page_is_blank, render_is_blank
from app.pipeline.extract_stage import read_pdf_page, set_aside_blank_pages


def test_empty_page_is_blank():
    assert native_page_is_blank("", [], 0)
    assert native_page_is_blank("  \n ", [], 0)


def test_text_picture_or_line_makes_a_page_not_blank():
    assert not native_page_is_blank("Hello", [], 0)
    assert not native_page_is_blank("", [[0, 0, 50, 50]], 0)
    assert not native_page_is_blank("", [], 3)


def make_pdf(path):
    document = fitz.open()
    document.new_page()  # 1: empty
    text_page = document.new_page()
    text_page.insert_text((72, 100), "This petition is filed under section nine of the Act.")
    box_page = document.new_page()
    box_page.draw_rect(fitz.Rect(100, 100, 300, 300))
    document.save(path)
    document.close()


def test_real_pdf_pages_are_told_apart(tmp_path):
    path = str(tmp_path / "pages.pdf")
    make_pdf(path)
    with fitz.open(path) as document:
        raws = [read_pdf_page(page, i + 1) for i, page in enumerate(document)]
    assert [raw["blank"] for raw in raws] == [True, False, False]
    assert [render_is_blank(path, n) for n in (1, 2, 3)] == [True, False, False]


def test_blank_pages_are_set_aside_without_review():
    raws = [{"blank": True}, {"blank": False}]
    records = [{"text": "", "needs_ocr": True, "ocr_status": None}, {"text": "x", "needs_ocr": False, "ocr_status": None}]
    assert set_aside_blank_pages(raws, records) == 1
    assert records[0]["ocr_status"] == "REJECTED" and records[0]["needs_ocr"] is False
    assert records[0]["review_reason"].startswith("BLANK_PAGE")
    assert records[1]["ocr_status"] is None
