"""Chat export: turns a conversation into a PDF, Word or CSV file.

The browser sends the conversation (document answers live only in the browser tab, so the server cannot read them from the database).
This module filters it, then writes the chosen format. It has no web or database code, so it is easy to test.
"""
import csv
import html
import io
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

FORMATS = {
    "pdf": ("application/pdf", "pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "csv": ("text/csv; charset=utf-8", "csv"),
}
SPEAKERS = {"user": "You", "assistant": "Lawyer AI"}
SOURCES = {"docs": "From your documents", "web": "From the web", "model": "Claude's own knowledge"}
# Tamil needs a font that has Tamil letters; the API image installs fonts-noto-core.
FONT_DIRS = ("/usr/share/fonts/truetype/noto", "/usr/share/fonts/noto", r"C:\Windows\Fonts")
TAMIL_FONT_FILE = "NotoSansTamil-Regular.ttf"


MAX_TOTAL_CHARS = 2_000_000  # about 1,000 pages; beyond this the file takes too long to build


class ExportError(Exception):
    """The export cannot be made; the message is safe to show to the user."""


@dataclass
class Turn:
    role: str
    text: str
    at: Optional[str] = None
    source: Optional[str] = None


@dataclass
class Filters:
    roles: list = field(default_factory=lambda: ["user", "assistant"])
    since: Optional[str] = None
    until: Optional[str] = None
    contains: Optional[str] = None
    include_metadata: bool = True


def parse_time(value: Optional[str]) -> Optional[datetime]:
    """ISO 8601 text to an aware datetime (no zone = UTC). None for empty or unreadable text."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def apply_filters(turns: list, filters: Filters) -> list:
    """Keeps the turns of the chosen speakers, inside the date range, that contain the search text. Order is kept."""
    since, until = parse_time(filters.since), parse_time(filters.until)
    needle = (filters.contains or "").strip().lower()
    kept = []
    for turn in turns:
        if turn.role not in filters.roles or not turn.text.strip():
            continue
        moment = parse_time(turn.at)
        if moment is not None and ((since and moment < since) or (until and moment > until)):
            continue
        if needle and needle not in turn.text.lower():
            continue
        kept.append(turn)
    return kept


def clock(turn: Turn) -> str:
    moment = parse_time(turn.at)
    return moment.strftime("%d %b %Y, %H:%M") if moment else ""


def meta_line(turn: Turn) -> str:
    parts = [clock(turn), SOURCES.get(turn.source or "", "")]
    return " · ".join(p for p in parts if p)


def safe_filename(title: str, extension: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() or "lawyer-ai-chat"
    return f"{stem[:60]}-{datetime.now().strftime('%Y%m%d')}.{extension}"


def csv_cell(value: str) -> str:
    """A cell that starts with = + - @ would run as a formula in Excel; a leading quote keeps it as text."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def build_csv(title: str, turns: list, filters: Filters) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    header = ["No", "Speaker", "Message"]
    if filters.include_metadata:
        header[1:1] = ["Time"]
        header.insert(3, "Source")
    writer.writerow(header)
    for number, turn in enumerate(turns, 1):
        row = [number, SPEAKERS[turn.role], csv_cell(turn.text.strip())]
        if filters.include_metadata:
            row = [number, clock(turn), SPEAKERS[turn.role], SOURCES.get(turn.source or "", ""), csv_cell(turn.text.strip())]
        writer.writerow(row)
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")  # BOM so Excel reads Tamil correctly


def build_docx(title: str, turns: list, filters: Filters) -> bytes:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Segoe UI", Pt(11)
    fonts = normal.element.rPr.rFonts
    fonts.set(qn("w:cs"), "Nirmala UI")  # complex-script (Tamil) font
    doc.add_heading(title, level=1)
    stamp = doc.add_paragraph(f"Exported {datetime.now().strftime('%d %b %Y, %H:%M')} · {len(turns)} messages")
    stamp.runs[0].font.color.rgb = RGBColor(0x60, 0x5E, 0x5C)
    for turn in turns:
        head = doc.add_paragraph()
        head.paragraph_format.space_before = Pt(10)
        head.paragraph_format.keep_with_next = True
        name = head.add_run(SPEAKERS[turn.role])
        name.bold = True
        name.font.color.rgb = RGBColor(0x0F, 0x6C, 0xBD) if turn.role == "user" else RGBColor(0x20, 0x1F, 0x1E)
        meta = meta_line(turn) if filters.include_metadata else ""
        if meta:
            extra = head.add_run(f"   {meta}")
            extra.font.size, extra.font.color.rgb = Pt(9), RGBColor(0x8A, 0x88, 0x86)
        for line in turn.text.strip().splitlines() or [""]:
            doc.add_paragraph(line)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def font_dir() -> Optional[str]:
    return next((d for d in FONT_DIRS if os.path.isfile(os.path.join(d, TAMIL_FONT_FILE))), None)


def shrink_pdf(data: bytes) -> bytes:
    """The layout engine embeds the whole Tamil font on every page (about 85 MB for a 2000-message chat). Keeping only the letters
    used and sharing one copy brings that down to a few hundred KB. If shrinking fails, the unshrunk file is still correct."""
    import fitz
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            doc.subset_fonts()
        except Exception:  # fontTools missing or an odd font: sharing identical objects below still removes most of the size
            pass
        return doc.tobytes(garbage=4, deflate=True)
    except Exception:
        return data


def build_pdf(title: str, turns: list, filters: Filters) -> bytes:
    import fitz

    def paragraphs(text: str) -> str:
        return "".join(f"<p>{html.escape(line)}</p>" for line in text.strip().splitlines() if line.strip())

    blocks = [f"<h1>{html.escape(title)}</h1><p class='meta'>Exported {datetime.now().strftime('%d %b %Y, %H:%M')} · {len(turns)} messages</p>"]
    for turn in turns:
        meta = meta_line(turn) if filters.include_metadata else ""
        extra = f" <span class='meta'>{html.escape(meta)}</span>" if meta else ""
        blocks.append(f"<div class='turn'><p class='who {turn.role}'>{SPEAKERS[turn.role]}{extra}</p>{paragraphs(turn.text)}</div>")
    css = ("body{font-family:sans-serif;font-size:10.5pt;line-height:1.4;color:#201f1e}h1{font-size:18pt;margin:0 0 2pt}"
           ".meta{color:#8a8886;font-size:9pt}.turn{margin-top:10pt}.who{font-weight:bold;margin:0 0 2pt}.user{color:#0f6cbd}p{margin:0 0 4pt}")
    directory = font_dir()
    if directory:
        css = f"@font-face{{font-family:Tamil;src:url({TAMIL_FONT_FILE})}}" + css.replace("sans-serif", "Tamil, sans-serif", 1)
    archive = fitz.Archive(directory) if directory else None
    story = fitz.Story(html="".join(blocks), user_css=css, archive=archive)
    out = io.BytesIO()
    writer = fitz.DocumentWriter(out)
    page = fitz.paper_rect("a4")
    area = page + (50, 50, -50, -50)
    more = 1
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
    writer.close()
    return shrink_pdf(out.getvalue())


BUILDERS = {"pdf": build_pdf, "docx": build_docx, "csv": build_csv}


def export_chat(fmt: str, title: str, turns: list, filters: Filters) -> tuple:
    """Returns (file bytes, media type, file name). Raises ExportError when nothing is left to export or the file cannot be built."""
    if fmt not in BUILDERS:
        raise ExportError(f"Unknown format '{fmt}'. Choose pdf, docx or csv.")
    kept = apply_filters(turns, filters)
    if not kept:
        raise ExportError("No messages match the chosen filters.")
    if sum(len(t.text) for t in kept) > MAX_TOTAL_CHARS:
        raise ExportError("This chat is too large to export in one file. Use the filters to export part of it.")
    try:
        data = BUILDERS[fmt](title, kept, filters)
    except Exception as exc:  # a failing library must not leak a stack trace to the user
        raise ExportError("The file could not be created. Please try again.") from exc
    media_type, extension = FORMATS[fmt]
    return data, media_type, safe_filename(title, extension)
