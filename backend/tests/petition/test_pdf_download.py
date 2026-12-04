"""PDF export: the font swap, the checks, private storage, the endpoint, and a real LibreOffice conversion."""
import inspect
import io
import shutil
import stat
import sys
import zipfile
from typing import Literal, get_args

from tests.petition.fakes import uid
import pytest

pytest.importorskip("docx")
import fitz  # noqa: E402
from docx import Document  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

from app.petition.api import cases  # noqa: E402
from app.petition.services import pdf_export  # noqa: E402
from app.petition.services.docx_builder import build_docx  # noqa: E402
from app.petition.services.generated_storage import GeneratedStorage  # noqa: E402
from app.petition.services.local_template_storage import InvalidTemplatePath, check_docx  # noqa: E402
from app.petition.services.pdf_export import PdfError, check_pdf, with_server_font  # noqa: E402
from app.petition.services.template_renderer import render  # noqa: E402
from tests.petition.assistant_helpers import FakeCaseRepo, FakeSession, complete_case_data, definition, docx_template, wire  # noqa: E402

ALICE = {"username": "alice", "role": "uploader"}
MALLORY = {"username": "mallory", "role": "uploader"}
needs_libreoffice = pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed here")


def pdf_bytes(width=595.3, height=841.9, pages=1) -> bytes:
    document = fitz.open()
    for _ in range(pages):
        document.new_page(width=width, height=height).insert_text((72, 72), "test")
    return document.tobytes()


def petition_docx(tmp_path, **fields) -> bytes:
    template = tmp_path / "template.docx"
    template.write_bytes(docx_template())
    from datetime import date
    return build_docx(template, render(definition(), complete_case_data(**fields), date(2026, 11, 10)).blocks)


# the font swap and the checks
def test_the_server_copy_uses_an_installed_tamil_font_and_stays_a_valid_docx(tmp_path):
    original = petition_docx(tmp_path)
    swapped = with_server_font(original)
    check_docx(swapped)
    with zipfile.ZipFile(io.BytesIO(original)) as a, zipfile.ZipFile(io.BytesIO(swapped)) as b:
        assert b'w:cs="TAU-Marutham"' in a.read("word/document.xml") and b'w:cs="TAU-Marutham"' not in b.read("word/document.xml")
        assert f'w:cs="{pdf_export.PDF_TAMIL_FONT}"'.encode() in b.read("word/document.xml")
        assert a.namelist() == b.namelist()
    assert Document(io.BytesIO(swapped)).paragraphs[0].text == Document(io.BytesIO(original)).paragraphs[0].text


def test_only_a_real_a4_pdf_with_pages_is_accepted():
    check_pdf(pdf_bytes())
    for bad in (b"not a pdf", b"%PDF-1.4 broken", pdf_bytes(width=612, height=792), b""):
        with pytest.raises(PdfError):
            check_pdf(bad)


# private storage for the PDF
def test_the_pdf_sits_next_to_the_docx_in_the_private_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    storage = GeneratedStorage()
    docx = storage.write(uid(5), uid(9), b"docx")
    assert docx == f"generated/{uid(5)}/{uid(9)}.docx" and storage.pdf_relative(docx) == f"generated/{uid(5)}/{uid(9)}.pdf"
    assert storage.existing_pdf(docx) is None
    path = storage.write_pdf(docx, pdf_bytes())
    assert path.name == f"{uid(9)}.pdf" and storage.existing_pdf(docx) == path
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    storage.delete(docx)
    assert not path.exists() and not (path.parent / f"{uid(9)}.docx").exists()


@pytest.mark.parametrize("bad", ["../x.pdf", "generated/../x.pdf", "/etc/passwd", "generated/5/9.exe", "generated/5/9.pdf.docx",
                                 "generated/a/9.pdf", "other/5/9.pdf"])
def test_pdf_paths_are_checked_like_every_other_path(tmp_path, monkeypatch, bad):
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    with pytest.raises(InvalidTemplatePath):
        GeneratedStorage().validate_path(bad)
    with pytest.raises(InvalidTemplatePath):
        GeneratedStorage().pdf_relative(bad)


def test_a_pdf_path_cannot_be_made_from_a_pdf_path(tmp_path, monkeypatch):
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    with pytest.raises(InvalidTemplatePath):
        GeneratedStorage().pdf_relative("generated/5/9.pdf")


# the endpoint
@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    session = wire(monkeypatch, FakeSession())
    repo = FakeCaseRepo(session)
    case = repo.create_case("alice", {})
    document = repo.add_document(case, "alice")
    document.file_path = GeneratedStorage().write(case.id, document.id, petition_docx(tmp_path))
    return session, document


def test_the_endpoint_offers_only_docx_and_pdf():
    annotation = inspect.signature(cases.download_document).parameters["format"].annotation
    assert annotation == Literal["docx", "pdf"] and get_args(annotation) == ("docx", "pdf")


def test_docx_stays_the_default(world):
    session, document = world
    response = cases.download_document(document.id, session, ALICE, format="docx")
    assert isinstance(response, FileResponse) and str(response.path).endswith(".docx")
    assert response.media_type.endswith("wordprocessingml.document")


def test_the_pdf_is_made_on_first_request_and_kept(world, monkeypatch):
    session, document = world
    calls = []
    monkeypatch.setattr(cases, "docx_to_pdf", lambda data: calls.append(len(data)) or pdf_bytes())
    first = cases.download_document(document.id, session, ALICE, format="pdf")
    second = cases.download_document(document.id, session, ALICE, format="pdf")
    assert len(calls) == 1 and str(first.path) == str(second.path) and str(first.path).endswith(".pdf")
    assert first.media_type == "application/pdf" and f'filename="petition_{document.id}.pdf"' in first.headers["content-disposition"]
    assert first.headers["cache-control"] == "no-store" and first.headers["x-content-type-options"] == "nosniff"


def test_another_user_cannot_get_the_pdf(world, monkeypatch):
    session, document = world
    called = []
    monkeypatch.setattr(cases, "docx_to_pdf", lambda data: called.append(1) or pdf_bytes())
    with pytest.raises(HTTPException) as caught:
        cases.download_document(document.id, session, MALLORY, format="pdf")
    assert caught.value.status_code == 404 and called == []


def test_a_failed_conversion_is_a_clear_503_without_details(world, monkeypatch):
    session, document = world
    def broken(_data):
        raise PdfError("soffice crashed at /tmp/secret/path")
    monkeypatch.setattr(cases, "docx_to_pdf", broken)
    with pytest.raises(HTTPException) as caught:
        cases.download_document(document.id, session, ALICE, format="pdf")
    assert caught.value.status_code == 503 and "secret" not in str(caught.value.detail) and "try again" in caught.value.detail
    assert GeneratedStorage().existing_pdf(document.file_path) is None  # nothing half-written is kept


def test_a_missing_docx_is_a_404_for_the_pdf_too(world):
    session, document = world
    GeneratedStorage().validate_path(document.file_path).unlink()
    with pytest.raises(HTTPException) as caught:
        cases.download_document(document.id, session, ALICE, format="pdf")
    assert caught.value.status_code == 404


# a real conversion with LibreOffice (skipped where it is not installed)
@needs_libreoffice
def test_a_real_petition_becomes_an_a4_pdf_with_correct_tamil(tmp_path):
    data = pdf_export.docx_to_pdf(petition_docx(tmp_path, court_city="சென்னை"))
    with fitz.open(stream=data, filetype="pdf") as pdf:
        assert len(pdf) >= 1 and abs(pdf[0].rect.width - 595.3) < 2 and abs(pdf[0].rect.height - 841.9) < 2
        fonts = {font[3] for page in pdf for font in page.get_fonts()}
        text = "".join("".join(page.get_text().split()) for page in pdf)
    assert any("NotoSerifTamil" in font for font in fonts) and not any("TAU" in font for font in fonts)
    assert "சென்னை" in text and "மேன்மைமிகு" in text and "{{" not in text
    assert "திருமணத்தை" in text  # a word ending in the ை sign, drawn correctly
