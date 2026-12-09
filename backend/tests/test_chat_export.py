"""Chat export: filters, the three file formats, and the /api/exports/chat endpoint."""
import base64
import csv
import io
import zipfile

import pytest

from app.services.chat_export import ExportError, Filters, Turn, apply_filters, export_chat

TURNS = [
    Turn("user", "What is the rent?", "2026-11-28T09:00:00Z"),
    Turn("assistant", "The rent is Rs 5,000 a month. [1]", "2026-11-28T09:00:05Z", "docs"),
    Turn("user", "=HYPERLINK(\"http://x\")", "2026-11-29T10:00:00Z"),
    Turn("assistant", "வணக்கம், இது ஒரு சோதனை.", "2026-11-29T10:00:03Z", "model"),
    Turn("assistant", "   ", "2026-11-29T10:01:00Z"),
]


def test_filters_by_speaker_date_and_search_text_and_drop_blank_messages():
    assert len(apply_filters(TURNS, Filters())) == 4
    assert [t.role for t in apply_filters(TURNS, Filters(roles=["assistant"]))] == ["assistant", "assistant"]
    on_29th = apply_filters(TURNS, Filters(since="2026-11-29"))
    assert [t.role for t in on_29th] == ["user", "assistant"] and on_29th[0].text.startswith("=HY")
    assert [t.text for t in apply_filters(TURNS, Filters(until="2026-11-28T23:59:59"))][0] == "What is the rent?"
    assert len(apply_filters(TURNS, Filters(contains="RENT"))) == 2


def test_csv_has_a_bom_for_excel_one_row_per_message_and_no_formula_injection():
    data, media, name = export_chat("csv", "My Chat!", TURNS, Filters())
    assert data.startswith(b"\xef\xbb\xbf") and media.startswith("text/csv") and name.startswith("my-chat-") and name.endswith(".csv")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert rows[0] == ["No", "Time", "Speaker", "Source", "Message"] and len(rows) == 5
    assert rows[2][3] == "From your documents" and rows[3][4].startswith("'=HYPERLINK")
    assert rows[4][4] == "வணக்கம், இது ஒரு சோதனை."


def test_csv_without_metadata_drops_time_and_source_columns():
    data, _, _ = export_chat("csv", "t", TURNS, Filters(include_metadata=False))
    assert next(csv.reader(io.StringIO(data.decode("utf-8-sig")))) == ["No", "Speaker", "Message"]


def test_word_file_is_a_valid_docx_holding_the_messages():
    from docx import Document
    data, media, name = export_chat("docx", "Chat", TURNS, Filters(roles=["assistant"]))
    assert zipfile.is_zipfile(io.BytesIO(data)) and name.endswith(".docx") and "wordprocessingml" in media
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    assert "The rent is Rs 5,000" in text and "வணக்கம்" in text and "What is the rent?" not in text


def test_pdf_file_is_a_valid_pdf_with_the_text():
    import fitz
    data, media, name = export_chat("pdf", "Chat", TURNS, Filters())
    assert data.startswith(b"%PDF") and media == "application/pdf" and name.endswith(".pdf")
    page_text = "".join(page.get_text() for page in fitz.open(stream=data, filetype="pdf"))
    assert "The rent is Rs 5,000" in page_text and "Lawyer AI" in page_text


def test_a_long_chat_flows_onto_more_pages():
    import fitz
    many = [Turn("assistant", "A long answer line. " * 40, "2026-11-28T09:00:00Z") for _ in range(60)]
    data, _, _ = export_chat("pdf", "Long", many, Filters())
    assert fitz.open(stream=data, filetype="pdf").page_count > 2


def test_nothing_left_after_filters_or_an_unknown_format_is_a_clear_error():
    with pytest.raises(ExportError, match="No messages match"):
        export_chat("pdf", "t", TURNS, Filters(contains="zzz-not-there"))
    with pytest.raises(ExportError, match="Unknown format"):
        export_chat("rtf", "t", TURNS, Filters())


def test_endpoint_needs_login_validates_input_and_returns_a_download():
    from app.api.auth import USERS
    from app.api.main import app
    from tests.asgi_client import Client
    admin = next(name for name, user in USERS.items() if user["role"] == "admin")
    headers = {"Authorization": "Basic " + base64.b64encode(f"{admin}:test-password-not-default".encode()).decode()}
    client = Client(app)
    body = {"format": "csv", "title": "Chat", "turns": [{"role": "user", "text": "hello", "at": "2026-11-28T09:00:00Z"}]}
    assert client.post("/api/exports/chat", json=body).status_code == 401
    ok = client.post("/api/exports/chat", json=body, headers=headers)
    assert ok.status_code == 200 and b"hello" in ok.content
    assert client.post("/api/exports/chat", json={**body, "format": "rtf"}, headers=headers).status_code == 422
    assert client.post("/api/exports/chat", json={**body, "filters": {"since": "not a date"}}, headers=headers).status_code == 422
    empty = client.post("/api/exports/chat", json={**body, "filters": {"contains": "zzz"}}, headers=headers)
    assert empty.status_code == 400 and "No messages match" in empty.json()["detail"]


def test_a_long_tamil_pdf_stays_small_because_the_font_is_not_repeated_on_every_page():
    many = [Turn("assistant", "வணக்கம் long answer line. " * 60, "2026-11-28T09:00:00Z") for _ in range(120)]
    data, _, _ = export_chat("pdf", "Long", many, Filters())
    assert len(data) < 1_000_000  # was about 3.4 MB for the same chat


def test_a_chat_over_the_size_limit_is_refused_with_advice_to_filter():
    huge = [Turn("assistant", "x" * 60000, "2026-11-28T09:00:00Z") for _ in range(40)]
    with pytest.raises(ExportError, match="too large"):
        export_chat("csv", "Huge", huge, Filters())
