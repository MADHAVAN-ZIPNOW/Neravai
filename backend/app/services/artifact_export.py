"""Download files for what Claude made in the chat: a PowerPoint deck (.pptx) from a 'slides' artifact and a Word file (.docx) from a 'document'
artifact. Both are built locally from the Markdown text of the artifact (the same text the screen previews), with libraries already in the project:
python-docx for Word, and for PowerPoint only the standard library (a .pptx is a zip of XML parts), so there is no new dependency.

Nothing is stored, sent anywhere or logged, and the text is only ever written into the file as escaped text: no macro, link target, external
relationship or embedded object can come out of it.
"""
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import List, Tuple
from xml.sax.saxutils import escape

MAX_SLIDES = 60
MAX_LINES_PER_SLIDE = 14
MAX_TEXT_CHARS = 600  # one bullet or title
BULLET = re.compile(r"^(\s*)[-*•]\s+(.*)$")
NUMBER = re.compile(r"^\s*\d+[.)]\s+(.*)$")
DIVIDER = re.compile(r"^\s*-{3,}\s*$")
HEADING = re.compile(r"^\s*(#{1,6})\s+(.*)$")
INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)")
XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def plain(text: str) -> str:
    """One line of Markdown as plain text (bold, italic, code marks and link syntax removed), safe to write into XML."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`", lambda m: m.group(1) or m.group(2) or m.group(3), text)
    return XML_BAD.sub("", text).strip()[:MAX_TEXT_CHARS]


@dataclass
class Slide:
    title: str = ""
    lines: List[Tuple[int, str, bool]] = field(default_factory=list)  # (level 0-2, text, is_bullet)


def parse_slides(markdown: str) -> List[Slide]:
    """'# Title' then '- bullet' lines, slides separated by a line of ---. The first slide is the title slide (its other lines are the subtitle)."""
    slides: List[Slide] = []
    for chunk in re.split(r"(?m)^\s*-{3,}\s*$", markdown.replace("\r", "")):
        slide = Slide()
        for raw in chunk.split("\n"):
            if not raw.strip():
                continue
            heading, bullet = HEADING.match(raw), BULLET.match(raw)
            if heading and not slide.title:
                slide.title = plain(heading.group(2))
            elif bullet:
                slide.lines.append((min(len(bullet.group(1)) // 2, 2), plain(bullet.group(2)), True))
            elif NUMBER.match(raw):
                slide.lines.append((0, plain(NUMBER.match(raw).group(1)), True))
            elif not slide.title and not slide.lines:
                slide.title = plain(raw.lstrip("# "))
            elif not re.match(r"^\s*notes?:", raw, re.I):  # speaker notes are not written into the file
                slide.lines.append((0, plain(raw), False))
        slide.lines = [line for line in slide.lines if line[1]][:MAX_LINES_PER_SLIDE]
        if slide.title or slide.lines:
            slides.append(slide)
    return slides[:MAX_SLIDES]


# ---- PowerPoint -------------------------------------------------------------------------------------------------------------------------------
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
GROUP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
         '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
BLUE, INK, GREY = "0F6CBD", "201F1E", "605E5C"  # the app's own colours
EMPTY_PARAGRAPH = '<a:p><a:endParaRPr lang="en-US"/></a:p>'


def rels(*items: Tuple[str, str, str]) -> str:
    body = "".join(f'<Relationship Id="{i}" Type="{REL}/{kind}" Target="{target}"/>' for i, kind, target in items)
    return XML + f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def placeholder(shape_id: int, name: str, ph: str, geometry: str = "", body: str = "") -> str:
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph {ph}/></p:nvPr></p:nvSpPr>'
            f'<p:spPr>{geometry}</p:spPr><p:txBody>{body or "<a:bodyPr/><a:lstStyle/>" + EMPTY_PARAGRAPH}</p:txBody></p:sp>')


def box(x: int, y: int, w: int, h: int) -> str:
    return f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'


def run(text: str, size: int = 0, color: str = "", bold: bool = False) -> str:
    attrs = (f' sz="{size}"' if size else "") + (' b="1"' if bold else "")
    fill = f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>' if color else ""
    return f'<a:r><a:rPr lang="en-US"{attrs} dirty="0">{fill}</a:rPr><a:t>{escape(text)}</a:t></a:r>'


def slide_xml(slide: Slide, first: bool) -> str:
    if first:
        title_geo, body_geo = box(914400, 2057400, 10363200, 1371600), box(914400, 3611880, 10363200, 1828800)
        title = placeholder(2, "Title", 'type="title"', title_geo,
                            f'<a:bodyPr anchor="b"/><a:lstStyle/><a:p>{run(slide.title or "Untitled", 4400, BLUE, True)}</a:p>')
        subtitle = "".join(f'<a:p><a:pPr marL="0" indent="0"><a:buNone/></a:pPr>{run(text, 2200, GREY)}</a:p>' for _, text, _ in slide.lines)
        body = placeholder(3, "Subtitle", 'idx="1"', body_geo, f'<a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>{subtitle or EMPTY_PARAGRAPH}')
    else:
        chars = sum(len(text) for _, text, _ in slide.lines)
        size = 2000 if len(slide.lines) <= 6 and chars <= 600 else 1600 if len(slide.lines) <= 10 and chars <= 1000 else 1300
        title = placeholder(2, "Title", 'type="title"', "", f'<a:bodyPr/><a:lstStyle/><a:p>{run(slide.title or " ")}</a:p>')
        paragraphs = ""
        for level, text, bullet in slide.lines:
            ppr = f'<a:pPr lvl="{level}"/>' if bullet else '<a:pPr marL="0" indent="0"><a:buNone/></a:pPr>'
            paragraphs += f"<a:p>{ppr}{run(text, size - 200 * level)}</a:p>"
        body = placeholder(3, "Content", 'idx="1"', "", f'<a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>{paragraphs or EMPTY_PARAGRAPH}')
    return XML + f'<p:sld {NS}><p:cSld><p:spTree>{GROUP}{title}{body}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'


def master_xml() -> str:
    level = lambda n, size, indent: (f'<a:lvl{n}pPr marL="{indent}" indent="-285750"><a:spcBef><a:spcPts val="600"/></a:spcBef><a:buClr><a:srgbClr val="{BLUE}"/></a:buClr>'
                                     f'<a:buFont typeface="Arial"/><a:buChar char="&#8226;"/><a:defRPr sz="{size}"><a:solidFill><a:srgbClr val="{INK}"/></a:solidFill>'
                                     f'<a:latin typeface="+mn-lt"/></a:defRPr></a:lvl{n}pPr>')
    title = placeholder(2, "Title Placeholder 1", 'type="title"', box(609600, 365760, 10972800, 1005840),
                        '<a:bodyPr anchor="ctr"><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master title style</a:t></a:r></a:p>')
    body = placeholder(3, "Text Placeholder 2", 'type="body" idx="1"', box(609600, 1554480, 10972800, 4572000),
                       '<a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:pPr lvl="0"/><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master text styles</a:t></a:r></a:p>')
    styles = (f'<p:txStyles><p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="3200" b="1"><a:solidFill><a:srgbClr val="{BLUE}"/></a:solidFill><a:latin typeface="+mj-lt"/>'
              f'</a:defRPr></a:lvl1pPr></p:titleStyle><p:bodyStyle>{level(1, 2000, 285750)}{level(2, 1800, 685800)}{level(3, 1600, 1085850)}</p:bodyStyle>'
              '<p:otherStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:otherStyle></p:txStyles>')
    clr = 'bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"'
    return (XML + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{GROUP}{title}{body}</p:spTree></p:cSld>'
            f'<p:clrMap {clr}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>{styles}</p:sldMaster>')


def layout_xml() -> str:
    bar = (f'<p:sp><p:nvSpPr><p:cNvPr id="4" name="Accent bar"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr>{box(0, 0, 182880, 6858000)}'
           f'<a:solidFill><a:srgbClr val="{BLUE}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')
    title = placeholder(2, "Title 1", 'type="title"', "", '<a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master title style</a:t></a:r></a:p>')
    body = placeholder(3, "Content Placeholder 2", 'idx="1"', "", '<a:bodyPr/><a:lstStyle/><a:p><a:pPr lvl="0"/><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master text styles</a:t></a:r></a:p>')
    return (XML + f'<p:sldLayout {NS} type="obj" preserve="1"><p:cSld name="Title and Content"><p:spTree>{GROUP}{bar}{title}{body}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


def theme_xml() -> str:
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = '<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    colours = "".join(f'<a:{name}><a:srgbClr val="{value}"/></a:{name}>' for name, value in (
        ("dk1", INK), ("lt1", "FFFFFF"), ("dk2", BLUE), ("lt2", "F3F2F1"), ("accent1", BLUE), ("accent2", "2B88D8"), ("accent3", "004578"),
        ("accent4", "8A8886"), ("accent5", "107C10"), ("accent6", "D83B01"), ("hlink", BLUE), ("folHlink", "8A8886")))
    font = lambda tag, face: f'<a:{tag}><a:latin typeface="{face}"/><a:ea typeface=""/><a:cs typeface=""/></a:{tag}>'
    return (XML + '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Lawyer AI"><a:themeElements>'
            f'<a:clrScheme name="Lawyer AI">{colours}</a:clrScheme><a:fontScheme name="Lawyer AI">{font("majorFont", "Segoe UI Semibold")}{font("minorFont", "Segoe UI")}</a:fontScheme>'
            f'<a:fmtScheme name="Lawyer AI"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}</a:lnStyleLst>'
            f'<a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme>'
            '</a:themeElements></a:theme>')


def build_pptx(title: str, markdown: str) -> bytes:
    """A 16:9 deck: an accent bar, a title slide, then one content slide per section. Raises ValueError when there is no slide to write."""
    slides = parse_slides(markdown)
    if not slides:
        raise ValueError("no slides in the text")
    if not slides[0].title and title:
        slides[0].title = plain(title)
    parts = {
        "[Content_Types].xml": XML + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                               '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
                               '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
                               '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
                               + "".join(f'<Override PartName="/ppt/slides/slide{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                                         for n in range(1, len(slides) + 1)) + "</Types>",
        "_rels/.rels": rels(("rId1", "officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": XML + f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'
                                + "".join(f'<p:sldId id="{255 + n}" r:id="rId{n + 1}"/>' for n in range(1, len(slides) + 1))
                                + '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
                                                *[(f"rId{n + 1}", "slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)],
                                                (f"rId{len(slides) + 2}", "theme", "theme/theme1.xml")),
        "ppt/slideMasters/slideMaster1.xml": master_xml(),
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": layout_xml(),
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")),
        "ppt/theme/theme1.xml": theme_xml(),
    }
    for n, slide in enumerate(slides, 1):
        parts[f"ppt/slides/slide{n}.xml"] = slide_xml(slide, n == 1)
        parts[f"ppt/slides/_rels/slide{n}.xml.rels"] = rels(("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():  # [Content_Types].xml first, as Office expects
            archive.writestr(name, data)
    return out.getvalue()


# ---- Word -------------------------------------------------------------------------------------------------------------------------------------

def add_runs(paragraph, text: str) -> None:
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**"):
            paragraph.add_run(XML_BAD.sub("", part[2:-2])).bold = True
        elif part.startswith("`"):
            paragraph.add_run(XML_BAD.sub("", part[1:-1])).font.name = "Consolas"
        elif part.startswith("*") and len(part) > 2:
            paragraph.add_run(XML_BAD.sub("", part[1:-1])).italic = True
        else:
            paragraph.add_run(XML_BAD.sub("", part))


def build_docx(title: str, markdown: str) -> bytes:
    """A Word file from the Markdown of a 'document' artifact: headings, bullet and numbered lists, tables, bold, italic and code. python-docx runs locally."""
    from docx import Document
    document = Document()
    document.add_heading(plain(title) or "Document", 0)
    rows: List[List[str]] = []
    in_code = False

    def flush_table() -> None:
        if not rows:
            return
        columns = max(len(row) for row in rows)
        table = document.add_table(rows=len(rows), cols=columns)
        table.style = "Table Grid"
        for r, row in enumerate(rows):
            for c in range(columns):
                cell = table.cell(r, c)
                cell.text = ""
                add_runs(cell.paragraphs[0], row[c] if c < len(row) else "")
                if r == 0:
                    for item in cell.paragraphs[0].runs:
                        item.bold = True
        rows.clear()

    for raw in markdown.replace("\r", "").split("\n"):
        line = raw.rstrip()
        if line.strip().startswith("```"):
            flush_table()
            in_code = not in_code
            continue
        if in_code:
            document.add_paragraph().add_run(XML_BAD.sub("", line)).font.name = "Consolas"
            continue
        if line.strip().startswith("|"):
            if not re.match(r"^\s*\|?\s*:?-{3,}", line):
                rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
            continue
        flush_table()
        heading, bullet, number = HEADING.match(line), BULLET.match(line), NUMBER.match(line)
        if not line.strip() or DIVIDER.match(line):
            continue
        if heading:
            document.add_heading(plain(heading.group(2)), min(len(heading.group(1)), 4))
        elif bullet:
            add_runs(document.add_paragraph(style="List Bullet"), bullet.group(2))
        elif number:
            add_runs(document.add_paragraph(style="List Number"), number.group(1))
        else:
            add_runs(document.add_paragraph(), line.strip())
    flush_table()
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
