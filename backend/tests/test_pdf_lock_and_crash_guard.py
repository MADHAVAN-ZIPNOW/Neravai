import threading
import time
from contextlib import contextmanager

import fitz

from app.core.config import settings
from app.pipeline import blank_pages, ocr_engine
from app.workers import crash_guard


def make_pdf(path: str, pages: int = 3) -> str:
    document = fitz.open()
    for number in range(pages):
        document.new_page().insert_text((72, 72), f"page {number} " * 30)
    document.save(path)
    document.close()
    return path


def test_pdf_opens_never_overlap_between_threads(tmp_path, monkeypatch):
    """MuPDF segfaults when two threads open a PDF together (worker crash loop on scanned PDFs)."""
    pdf = make_pdf(str(tmp_path / "scan.pdf"))
    real_open = fitz.open
    state = {"now": 0, "peak": 0}
    guard = threading.Lock()

    def counting_open(*args, **kwargs):
        with guard:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(0.02)  # widen the window in which a second thread could get in
        try:
            return real_open(*args, **kwargs)
        finally:
            with guard:
                state["now"] -= 1

    monkeypatch.setattr(fitz, "open", counting_open)
    threads = [threading.Thread(target=ocr_engine.render_gray, args=(pdf, 1 + i % 3, 72)) for i in range(6)]
    threads += [threading.Thread(target=blank_pages.render_is_blank, args=(pdf, 1)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert state["peak"] == 1


def test_render_still_returns_the_page_image(tmp_path):
    gray = ocr_engine.render_gray(make_pdf(str(tmp_path / "a.pdf")), 2, 72)
    assert gray.ndim == 2 and gray.shape[0] > 100


def fake_db_with_job(meta):
    store = {"meta": meta}

    @contextmanager
    def fake_db():
        yield None

    return store, fake_db


def test_crash_count_increases_and_loop_is_detected(monkeypatch):
    store, fake_db = fake_db_with_job({"file_hash": "x"})
    monkeypatch.setattr(crash_guard, "db", fake_db)
    monkeypatch.setattr(crash_guard, "get_job", lambda conn, job_id: {"meta": store["meta"]})
    monkeypatch.setattr(crash_guard, "update_job", lambda conn, job_id, meta: store.update(meta=meta))
    counts = [crash_guard.record_worker_death(5) for _ in range(settings.max_retries + 1)]
    assert counts == list(range(1, settings.max_retries + 2))
    assert store["meta"]["file_hash"] == "x"  # other meta untouched
    assert not crash_guard.is_crash_loop(settings.max_retries)
    assert crash_guard.is_crash_loop(settings.max_retries + 1)


def test_unknown_job_counts_zero(monkeypatch):
    store, fake_db = fake_db_with_job({})
    monkeypatch.setattr(crash_guard, "db", fake_db)
    monkeypatch.setattr(crash_guard, "get_job", lambda conn, job_id: None)
    assert crash_guard.record_worker_death(404) == 0
