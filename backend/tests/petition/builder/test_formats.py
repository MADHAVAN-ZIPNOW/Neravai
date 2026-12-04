"""The builder accepts any common petition file up to 150 MB: the kind is found from the bytes, never the name, and each kind
is read into paragraphs. Made-up content only; LibreOffice and OCR cases run only where those tools exist."""
import io
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile

import fitz
from tests.petition.fakes import uid
import pytest
from docx import Document

from app.petition.builder import extract as extract_module
from app.petition.builder import source_storage
from app.petition.builder.convert import UnsupportedFile, image_extension, image_to_pdf
from app.petition.builder.extract import MAX_BYTES, MAX_PAGES, SUPPORTED_FORMATS, detect_kind, extract

LONG_TEXT = ("The petitioner submits that the marriage was solemnized according to the usual rites and customs and that the "
             "parties have been living separately for a long time with no possibility of living together again. ") * 3
needs_soffice = pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice (soffice) is not installed here")
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed here")


def docx_bytes(*lines: str, extra_files: dict[str, bytes] | None = None) -> bytes:
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    if not extra_files:
        return buffer.getvalue()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.namelist():
            target.writestr(item, source.read(item))
        for name, content in extra_files.items():
            target.writestr(name, content)
    return out.getvalue()


def odt_stub(extra: dict[str, bytes] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text", compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", "<office:document-content/>")
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return out.getvalue()


def ole_stub(*, word: bool = True, macros: bool = False) -> bytes:
    body = b"\x00" * 512
    if word:
        body += "WordDocument".encode("utf-16-le")
    if macros:
        body += "_VBA_PROJECT_CUR".encode("utf-16-le")
    return bytes.fromhex("D0CF11E0A1B11AE1") + body


def png_bytes(text_lines: list[str] | None = None) -> bytes:
    """A real PNG: blank, or with the lines of text drawn big enough for OCR."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    for i, line in enumerate(text_lines or []):
        page.insert_text((40, 60 + i * 26), line, fontsize=15)
    return page.get_pixmap(dpi=200).tobytes("png")


def soffice_convert(data: bytes, source_ext: str, target_filter: str, target_ext: str) -> bytes:
    with tempfile.TemporaryDirectory() as work:
        source = os.path.join(work, f"in.{source_ext}")
        with open(source, "wb") as handle:
            handle.write(data)
        subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation=file://{work}/profile", "--convert-to",
                        target_filter, "--outdir", work, source], capture_output=True, timeout=150, check=True)
        with open(os.path.join(work, f"in.{target_ext}"), "rb") as handle:
            return handle.read()


# detection ---------------------------------------------------------------------------------------------------------
def test_limits_and_the_format_list():
    assert MAX_BYTES == 150 * 1024 * 1024 and MAX_PAGES == 300
    assert {f["kind"] for f in SUPPORTED_FORMATS} == {"pdf", "docx", "doc", "rtf", "odt", "txt", "image"}
    assert all(e.startswith(".") and e == e.lower() for f in SUPPORTED_FORMATS for e in f["extensions"])
    images = next(f for f in SUPPORTED_FORMATS if f["kind"] == "image")["extensions"]
    assert {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"} == set(images)


def test_every_kind_is_found_from_its_bytes():
    bmp = b"BM" + struct.pack("<IHHI", 100, 0, 0, 54) + struct.pack("<I", 40) + b"\x00" * 40
    expected = {
        "pdf": b"%PDF-1.7 rest of the file", "docx": docx_bytes("Hello"), "odt": odt_stub(), "doc": ole_stub(),
        "rtf": b"{\\rtf1\\ansi Hello there}", "txt": "A plain text petition, line one.\nLine two.".encode(),
    }
    for kind, data in expected.items():
        assert detect_kind(data) == kind, kind
    images = {"jpg": b"\xff\xd8\xff\xe0" + b"\x00" * 20, "png": png_bytes(), "tif": b"II*\x00" + b"\x00" * 20,
              "tif2": b"MM\x00*" + b"\x00" * 20, "bmp": bmp, "webp": b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 8}
    for name, data in images.items():
        assert detect_kind(data) == "image", name
    assert [image_extension(images[k]) for k in ("jpg", "png", "tif", "bmp", "webp")] == ["jpg", "png", "tif", "bmp", "webp"]


def test_text_in_tamil_and_in_utf16_is_text():
    assert detect_kind("மனுதாரர் தெரிவிப்பது இதுவே ஆகும்.\nஇரண்டாவது வரி இங்கே.".encode("utf-8")) == "txt"
    assert detect_kind("A plain text petition in sixteen bit form.".encode("utf-16")) == "txt"
    assert detect_kind(b"\xef\xbb\xbf" + "With a byte order mark, still text.".encode()) == "txt"


def test_a_name_that_starts_with_bm_is_not_a_bitmap():
    assert detect_kind(b"BMW is a car company and this is only text.") == "txt"


@pytest.mark.parametrize("data", [
    b"", b"short", bytes(range(128, 256)) * 20, os.urandom(0) + b"\x00\x01\x02" * 100, b"PK\x03\x04 not really a zip",
    b"MZ\x90\x00 an executable header", ole_stub(word=False)])
def test_other_files_are_refused(data):
    with pytest.raises(UnsupportedFile):
        detect_kind(data)


def test_files_with_macros_are_refused():
    macro_docx = docx_bytes("Hello", extra_files={"word/vbaProject.bin": b"x"})
    for data in (macro_docx, odt_stub({"Basic/Standard/Module1.xml": b"x"}), ole_stub(macros=True)):
        with pytest.raises(UnsupportedFile, match="macros"):
            detect_kind(data)


def test_a_zip_that_is_not_a_petition_is_refused_with_the_accepted_list():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("notes.txt", "hello")
    with pytest.raises(UnsupportedFile, match="Accepted"):
        detect_kind(out.getvalue())


def test_the_size_limit_is_checked_at_the_boundary(monkeypatch):
    stub = b"%PDF-1.7 " + b"x" * 11  # a real 150 MB file is never built in a test: the limit is lowered to this size
    monkeypatch.setattr(extract_module, "MAX_BYTES", len(stub))
    assert detect_kind(stub) == "pdf"
    with pytest.raises(UnsupportedFile, match="between 1 byte and"):
        detect_kind(stub + b"x")


# reading -----------------------------------------------------------------------------------------------------------
def test_plain_text_is_one_paragraph_per_line():
    lines = [f"Line {i}: {LONG_TEXT[:60]}" for i in range(1, 8)]
    data = ("\n\n".join(lines) + "\n").encode()
    result = extract(data)
    assert result.method == "txt" and result.page_count == 1
    assert [p.text for p in result.paras] == lines


def test_tamil_and_utf16_text_are_read():
    tamil = "\n".join(["மனுதாரர் தெரிவிப்பது இதுவே ஆகும், இந்து திருமண சட்டப்படி மனு தாக்கல் செய்யப்படுகிறது."] * 6)
    assert extract(tamil.encode()).paras[0].text.startswith("மனுதாரர்")
    assert len(extract(LONG_TEXT.encode("utf-16")).paras) == 1


def test_a_text_file_with_almost_no_words_is_refused():
    with pytest.raises(UnsupportedFile, match="Very little text"):
        extract(b"Only a few words in this plain text file.")


def test_a_picture_becomes_a_pdf_with_one_page_without_needing_ocr():
    pdf = image_to_pdf(png_bytes())
    assert pdf.startswith(b"%PDF-")
    with fitz.open(stream=pdf, filetype="pdf") as document:
        assert document.page_count == 1


def test_a_damaged_picture_is_refused_cleanly():
    with pytest.raises(UnsupportedFile):
        image_to_pdf(b"\x89PNG\r\n\x1a\n" + b"not really png data")


@needs_tesseract
def test_a_scanned_picture_is_read_by_ocr():
    lines = [LONG_TEXT[i:i + 62] for i in range(0, 62 * 8, 62)]
    result = extract(png_bytes(lines))
    assert result.method == "image_ocr" and result.page_count == 1
    assert any("OCR" in w for w in result.warnings)
    assert "petitioner" in " ".join(p.text for p in result.paras).lower()


@needs_soffice
def test_rtf_odt_and_old_word_files_are_converted_and_read():
    rtf = ("{\\rtf1\\ansi\\deff0 {\\fonttbl{\\f0 Times New Roman;}} " + "\\par ".join(LONG_TEXT.split(". ")) + "\\par }").encode()
    assert extract(rtf).method == "rtf"
    odt = soffice_convert(rtf, "rtf", "odt", "odt")
    old_doc = soffice_convert(rtf, "rtf", "doc:MS Word 97", "doc")
    assert detect_kind(odt) == "odt" and detect_kind(old_doc) == "doc"
    for data, method in ((odt, "odt"), (old_doc, "doc")):
        result = extract(data)
        assert result.method == method and "petitioner" in " ".join(p.text for p in result.paras).lower()


@needs_soffice
def test_a_broken_old_word_file_is_refused_not_crashed():
    with pytest.raises(UnsupportedFile):
        extract(ole_stub())  # starts and names itself like Word, but is not a real document


# stored files ------------------------------------------------------------------------------------------------------
def test_every_kind_has_a_stored_extension(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    assert [source_storage.extension_for(k) for k in ("pdf", "docx", "doc", "rtf", "odt", "txt")] == [
        "pdf", "docx", "doc", "rtf", "odt", "txt"]
    assert source_storage.extension_for("image", png_bytes()) == "png"
    assert source_storage.extension_for("image", b"\xff\xd8\xff\xe0 data") == "jpg"
    for build_id, extension in enumerate(source_storage.EXTENSIONS, start=1):
        build_id = uid(build_id)
        relative = source_storage.write(build_id, extension, b"data")
        assert relative == f"builds/{build_id}/source.{extension}" and source_storage.read(relative) == b"data"
        source_storage.delete(relative)
        assert not os.path.exists(tmp_path / "builds" / str(build_id))


def test_write_accepts_a_kind_and_picks_the_picture_extension(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    assert source_storage.write(uid(3), "image", png_bytes()) == f"builds/{uid(3)}/source.png"
    assert source_storage.write(uid(4), "txt", b"hello there, a plain text file") == f"builds/{uid(4)}/source.txt"
    with pytest.raises(ValueError):
        source_storage.write(uid(5), "image", b"not a picture at all")


def test_path_safety_is_unchanged_for_the_new_extensions(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    for bad in ("builds/7/source.exe", "builds/7/source.PNG", "builds/7/../../source.png", "builds/x/source.png",
                "builds/7/other.png", "/abs/source.png", "builds/7/source.png/extra"):
        with pytest.raises(ValueError):
            source_storage.read(bad)
    for extension, build_id in (("exe", uid(7)), ("svg", uid(7)), ("png", 0), ("png", 7), ("png", True)):
        with pytest.raises(ValueError):
            source_storage.relative_path(build_id, extension)
    source_storage.delete("../../nonsense")  # never raises


def test_a_word_file_that_unpacks_to_far_too_much_is_refused(monkeypatch):
    """A DOCX is a ZIP inside; a small file that unpacks to gigabytes (a bomb) must be refused before it is read."""
    import io
    import zipfile

    from app.petition.builder import extract

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"<w:document/>" + b" " * 4096)
    monkeypatch.setattr(extract, "MAX_UNPACKED_DOCUMENT_BYTES", 1024)
    with pytest.raises(extract.UnsupportedFile, match="unpacks to far more"):
        extract.detect_kind(buffer.getvalue())
