"""Regression: photo-only pages are cut out of the PDF, so that must happen before the PDF is closed.

Before the fix, extract() called set_aside_photo_pages() after the `with fitz.open(...)` block had closed the
document, and every PDF holding a photo-only page failed with "ValueError: document closed".
"""
from contextlib import contextmanager

import fitz

from app.pipeline import extract_stage


class FakeCtx:
    version_id = 1
    job_id = 1
    meta: dict = {}

    def __init__(self, pdf_path: str):
        self.normalized_pdf = pdf_path
        self.meta = {"normalized_kind": "pdf", "rel_path": "case/photo.pdf"}
        self.infos: list = []

    def save_meta(self):
        pass

    def info(self, stage, message):
        self.infos.append(message)


@contextmanager
def fake_db():
    yield None


def make_pdf(path: str) -> str:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Court order text. " * 20)
    document.save(path)
    document.close()
    return path


def test_photo_pages_are_set_aside_while_the_pdf_is_still_open(tmp_path, monkeypatch):
    seen = {}

    def fake_set_aside(document, raws, records, rel_path):
        seen["closed"] = document.is_closed
        document[0].get_text()  # raises "document closed" if the PDF was closed too early
        return 0

    monkeypatch.setattr(extract_stage, "set_aside_photo_pages", fake_set_aside)
    monkeypatch.setattr(extract_stage, "db", fake_db)
    monkeypatch.setattr(extract_stage, "delete_derived", lambda conn, version_id: None)
    monkeypatch.setattr(extract_stage, "save_pages", lambda conn, version_id, records: seen.update(saved=records))
    monkeypatch.setattr(extract_stage, "update_version", lambda conn, version_id, **fields: None)
    ctx = FakeCtx(make_pdf(str(tmp_path / "photo.pdf")))

    extract_stage.extract(ctx)

    assert seen["closed"] is False
    assert len(seen["saved"]) == 1
