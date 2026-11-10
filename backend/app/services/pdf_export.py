"""Turns the generated DOCX into a PDF with LibreOffice (already in the backend image). Everything stays on this
server: no file or text is sent anywhere."""
import io
import logging
import os
import subprocess
import tempfile
import threading
import zipfile

import fitz  # PyMuPDF

log = logging.getLogger("app.pdf")
PDF_TAMIL_FONT = "Noto Serif Tamil"  # installed in the backend image (regular and bold); TAU-Marutham is not
WORD_TAMIL_FONT = "TAU-Marutham"
CONVERT_TIMEOUT_SECONDS = 150
A4_WIDTH_PT = 595.3
_ONE_AT_A_TIME = threading.Semaphore(1)  # LibreOffice is heavy: convert one file at a time


class PdfError(Exception):
    """The PDF could not be made."""


def with_server_font(docx: bytes) -> bytes:
    """The DOCX names TAU-Marutham for Tamil. This server has no such font, and a wrong substitute draws the 'ை' sign badly,
    so a copy is made with a Tamil font that is installed here. The DOCX the lawyer downloads is not changed."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(docx)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename in ("word/document.xml", "word/styles.xml"):
                data = data.replace(f'w:cs="{WORD_TAMIL_FONT}"'.encode(), f'w:cs="{PDF_TAMIL_FONT}"'.encode())
            target.writestr(item, data)
    return out.getvalue()


def check_pdf(data: bytes) -> None:
    """A real PDF, with at least one page, on A4 paper."""
    if not data.startswith(b"%PDF"):
        raise PdfError("The converter did not produce a PDF")
    try:
        with fitz.open(stream=data, filetype="pdf") as pdf:
            if len(pdf) == 0 or abs(pdf[0].rect.width - A4_WIDTH_PT) > 2:
                raise PdfError("The PDF is empty or not A4")
    except (RuntimeError, ValueError) as exc:
        raise PdfError("The PDF cannot be opened") from exc


def docx_to_pdf(docx: bytes) -> bytes:
    with _ONE_AT_A_TIME, tempfile.TemporaryDirectory(prefix="pdf_") as work:
        source, target = os.path.join(work, "petition.docx"), os.path.join(work, "petition.pdf")
        with open(source, "wb") as handle:
            handle.write(with_server_font(docx))
        command = ["soffice", "--headless", "--norestore", "--nolockcheck",
                   f"-env:UserInstallation=file://{work}/profile", "--convert-to", "pdf:writer_pdf_Export",
                   "--outdir", work, source]
        try:
            run = subprocess.run(command, capture_output=True, timeout=CONVERT_TIMEOUT_SECONDS, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            log.error("pdf conversion did not run: %s", type(exc).__name__)
            raise PdfError("PDF conversion failed") from exc
        if run.returncode != 0 or not os.path.isfile(target):
            log.error("pdf conversion failed: exit %s", run.returncode)
            raise PdfError("PDF conversion failed")
        with open(target, "rb") as handle:
            data = handle.read()
    check_pdf(data)
    return data
