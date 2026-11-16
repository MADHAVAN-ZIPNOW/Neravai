"""Turns the other petition formats into something the builder already reads: old Word, RTF and ODT into DOCX (with
LibreOffice, which is already in the backend image), and a picture into a one-page-per-frame PDF for OCR. Everything stays
on this server. Logs hold only error types, never file text."""
import io
import logging
import os
import struct
import subprocess
import tempfile
import zipfile
from typing import Optional

log = logging.getLogger("app.template_builder")
CONVERT_TIMEOUT_SECONDS = 120
DOCX_FILTER = "docx:MS Word 2007 XML"
BMP_HEADER_SIZES = {12, 40, 52, 56, 64, 108, 124}


class UnsupportedFile(Exception):
    """The file is not a readable petition file of an accepted kind."""


def image_extension(data: bytes) -> Optional[str]:
    """'jpg', 'png', 'tif', 'bmp' or 'webp' from the picture's own first bytes, or None if it is not a picture."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "tif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    # 'BM' alone would match any text that starts with those letters, so the rest of the BMP header is checked too
    if data[:2] == b"BM" and data[6:10] == b"\x00\x00\x00\x00" and len(data) >= 18 \
            and struct.unpack("<I", data[14:18])[0] in BMP_HEADER_SIZES:
        return "bmp"
    return None


def to_docx(data: bytes, kind: str) -> bytes:
    """DOCX bytes made from an old Word (.doc), RTF or ODT file. Raises UnsupportedFile if it cannot be converted."""
    from app.petition.services import pdf_export  # shares its one-at-a-time lock: LibreOffice is heavy

    with pdf_export._ONE_AT_A_TIME, tempfile.TemporaryDirectory(prefix="build_") as work:
        source, target = os.path.join(work, f"petition.{kind}"), os.path.join(work, "petition.docx")
        with open(source, "wb") as handle:
            handle.write(data)
        command = ["soffice", "--headless", "--norestore", "--nolockcheck", f"-env:UserInstallation=file://{work}/profile",
                   "--convert-to", DOCX_FILTER, "--outdir", work, source]
        try:
            run = subprocess.run(command, capture_output=True, timeout=CONVERT_TIMEOUT_SECONDS, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            log.error("build conversion did not run: %s", type(exc).__name__)
            raise UnsupportedFile(f"The {kind.upper()} file could not be converted. Save it as DOCX or PDF and upload that.") from exc
        if run.returncode != 0 or not os.path.isfile(target):
            log.error("build conversion failed: %s exit %s", kind, run.returncode)
            raise UnsupportedFile(f"The {kind.upper()} file could not be converted. Save it as DOCX or PDF and upload that.")
        with open(target, "rb") as handle:
            converted = handle.read()
    try:
        with zipfile.ZipFile(io.BytesIO(converted)) as archive:
            if "word/document.xml" in archive.namelist():
                return converted
    except zipfile.BadZipFile:
        pass
    raise UnsupportedFile(f"The {kind.upper()} file could not be converted. Save it as DOCX or PDF and upload that.")


def image_to_pdf(data: bytes) -> bytes:
    """A PDF with one page per picture frame (a TIFF can have many), ready for the OCR path."""
    import fitz

    extension = image_extension(data) or ""
    try:
        with fitz.open(stream=data, filetype=extension) as picture:
            return picture.convert_to_pdf()
    except Exception as first:  # noqa: BLE001 - MuPDF raises several error types; fall back to Pillow once
        log.warning("picture read by MuPDF failed (%s); trying Pillow", type(first).__name__)
    try:
        from PIL import Image

        buffer = io.BytesIO()
        with Image.open(io.BytesIO(data)) as picture:
            picture.convert("RGB").save(buffer, "PNG")
        with fitz.open(stream=buffer.getvalue(), filetype="png") as converted:
            return converted.convert_to_pdf()
    except Exception as second:  # noqa: BLE001 - a damaged or oversized picture must give a clear refusal
        log.error("picture could not be read: %s", type(second).__name__)
        raise UnsupportedFile("The picture could not be read. Upload a clear JPG, PNG or TIFF, or a PDF.") from second
