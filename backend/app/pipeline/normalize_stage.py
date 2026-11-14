import csv
import json
import os
import subprocess
from html.parser import HTMLParser

from app.pipeline.context import JobContext
from app.pipeline.errors import PermanentError, RetryableError

OFFICE_TYPES = {"docx", "doc", "odt", "pptx", "ppt", "rtf"}
PAGE_CHAR_LIMIT = 3500
SHEET_ROWS_PER_PAGE = 150
SOFFICE_TIMEOUT_SECONDS = 300


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def run_soffice(source: str, out_dir: str, target: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    profile = f"file:///tmp/lo_profile_{os.getpid()}"
    command = ["soffice", "--headless", "--norestore", "--nolockcheck", f"-env:UserInstallation={profile}",
               "--convert-to", target, "--outdir", out_dir, source]
    try:
        subprocess.run(command, capture_output=True, timeout=SOFFICE_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise RetryableError("LibreOffice conversion timed out")
    output = os.path.join(out_dir, os.path.splitext(os.path.basename(source))[0] + "." + target)
    if not os.path.exists(output):
        raise PermanentError("document could not be converted (corrupt or unsupported content)")
    return output


def split_text_pages(text: str) -> list:
    pages, current = [], ""
    for paragraph in text.split("\n\n"):
        if current and len(current) + len(paragraph) > PAGE_CHAR_LIMIT:
            pages.append(current.strip())
            current = ""
        current += paragraph + "\n\n"
    if current.strip():
        pages.append(current.strip())
    return pages or [""]


def read_text_file(path: str) -> str:
    raw = open(path, "rb").read()
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "replace")


def rows_to_pages(rows: list, title: str) -> list:
    rows = [[str(c).strip() if c is not None else "" for c in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if not rows:
        return []
    header = " | ".join(rows[0])
    pages = []
    for start in range(0, len(rows), SHEET_ROWS_PER_PAGE):
        body = [" | ".join(row) for row in rows[start:start + SHEET_ROWS_PER_PAGE]]
        lines = [f"{title}"] + ([header] if start else []) + body
        pages.append({"text": "\n".join(lines), "layout_type": "table"})
    return pages


def spreadsheet_pages(path: str, file_type: str, work_dir: str) -> list:
    if file_type == "csv":
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as handle:
            return rows_to_pages(list(csv.reader(handle)), os.path.basename(path))
    from openpyxl import load_workbook

    source = run_soffice(path, work_dir, "xlsx") if file_type == "xls" else path
    workbook = load_workbook(source, read_only=True, data_only=True)
    pages = []
    for sheet in workbook.worksheets:
        pages.extend(rows_to_pages(list(sheet.iter_rows(values_only=True)), f"Sheet: {sheet.title}"))
    return pages


def image_to_pdf(path: str, output: str) -> None:
    import fitz

    try:
        document = fitz.open(path)
        pdf = fitz.open("pdf", document.convert_to_pdf())
    except Exception:
        from PIL import Image

        converted = output + ".png"
        Image.open(path).convert("RGB").save(converted)
        pdf = fitz.open("pdf", fitz.open(converted).convert_to_pdf())
    pdf.save(output)


def normalize(ctx: JobContext) -> None:
    file_type = ctx.meta["file_type"]
    source = ctx.source_path
    work_dir = ctx.work_dir
    os.makedirs(work_dir, exist_ok=True)
    if file_type == "pdf":
        ctx.meta.update(normalized_kind="pdf", normalized_pdf=source)
    elif file_type in OFFICE_TYPES:
        converted = run_soffice(source, work_dir, "pdf")
        target = os.path.join(work_dir, "normalized.pdf")
        os.replace(converted, target)
        ctx.meta.update(normalized_kind="pdf", normalized_pdf=target)
    elif file_type == "image":
        target = os.path.join(work_dir, "normalized.pdf")
        image_to_pdf(source, target)
        ctx.meta.update(normalized_kind="pdf", normalized_pdf=target)
    else:
        if file_type in ("xlsx", "xls", "csv"):
            pages = spreadsheet_pages(source, file_type, work_dir)
        elif file_type == "html":
            parser = TextExtractor()
            parser.feed(read_text_file(source))
            pages = [{"text": t, "layout_type": "text"} for t in split_text_pages("".join(parser.parts))]
        else:
            pages = [{"text": t, "layout_type": "text"} for t in split_text_pages(read_text_file(source))]
        with open(os.path.join(work_dir, "pages.json"), "w", encoding="utf-8") as handle:
            json.dump(pages, handle, ensure_ascii=False)
        ctx.meta.update(normalized_kind="pages", pages_json=os.path.join(work_dir, "pages.json"))
    ctx.save_meta()
