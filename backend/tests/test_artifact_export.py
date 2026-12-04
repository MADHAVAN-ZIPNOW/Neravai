"""Claude Ability: the .pptx and .docx download of slides and document artifacts (made-up content only), and the /api/chat/export route."""
import base64
import io
import posixpath
import re
import zipfile
from xml.dom import minidom

import pytest

from app.api.auth import USERS
from app.api.main import app
from app.services.artifact_export import build_docx, build_pptx, parse_slides, plain
from tests.asgi_client import Client

DECK = """# Bail basics for new advocates
A made-up training deck
---
# What bail is
- A release from custody on conditions
  - regular bail
  - anticipatory bail
- Decided by the court, not the police
---
# Checklist
1. Read the charge sheet
2. Check the surety papers
Notes: say this slowly
"""


def parts(data: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name).decode("utf-8") for name in archive.namelist()}


def test_slides_are_split_on_dashes_with_levels_and_without_speaker_notes():
    slides = parse_slides(DECK)
    assert [s.title for s in slides] == ["Bail basics for new advocates", "What bail is", "Checklist"]
    assert slides[0].lines == [(0, "A made-up training deck", False)]
    assert slides[1].lines == [(0, "A release from custody on conditions", True), (1, "regular bail", True), (1, "anticipatory bail", True),
                               (0, "Decided by the court, not the police", True)]
    assert slides[2].lines == [(0, "Read the charge sheet", True), (0, "Check the surety papers", True)]  # "Notes:" is not written into the file


def test_the_deck_is_a_complete_package_with_well_formed_xml_and_working_relationships():
    files = parts(build_pptx("ignored", DECK))
    assert list(files)[0] == "[Content_Types].xml"
    for name, data in files.items():
        minidom.parseString(data.encode("utf-8"))  # every part is well-formed XML
    assert sorted(n for n in files if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)) == ["ppt/slides/slide1.xml", "ppt/slides/slide2.xml", "ppt/slides/slide3.xml"]
    for rel_name, data in files.items():  # every relationship points at a part that exists
        if rel_name.endswith(".rels"):
            folder = posixpath.dirname(posixpath.dirname(rel_name))  # the folder of the part the .rels file belongs to
            for target in re.findall(r'Target="([^"]+)"', data):
                assert posixpath.normpath(posixpath.join(folder, target)) in files, (rel_name, target)
    typed = re.findall(r'PartName="/([^"]+)"', files["[Content_Types].xml"])
    assert all(name in files for name in typed)  # no content type for a missing part
    presentation = files["ppt/presentation.xml"]
    assert presentation.count("<p:sldId ") == 3 and 'cx="12192000" cy="6858000"' in presentation  # 16:9
    assert "Bail basics for new advocates" in files["ppt/slides/slide1.xml"] and "anticipatory bail" in files["ppt/slides/slide2.xml"]
    assert 'lvl="1"' in files["ppt/slides/slide2.xml"] and "say this slowly" not in "".join(files.values())


def test_text_is_escaped_and_nothing_executable_or_external_comes_out():
    hostile = "# <script>alert(1)</script> & co\n- [click](https://example.org/x) **bold** `code`\n- a\x00b\n"
    files = parts(build_pptx("t", hostile))
    slide = files["ppt/slides/slide1.xml"]
    assert "<script>" not in slide and "&lt;script&gt;" in slide and "&amp; co" in slide
    assert "click (https://example.org/x) bold code" in slide and "\x00" not in slide
    assert 'TargetMode="External"' not in "".join(files.values()) and not any(n.endswith((".bin", ".vba", ".exe")) or "embeddings" in n for n in files)


def test_no_text_means_no_file_and_the_size_is_bounded():
    for empty in ("", "   \n\n", "---\n---"):
        with pytest.raises(ValueError):
            build_pptx("t", empty)
    many = "\n---\n".join(f"# s{i}\n- a" for i in range(500))
    assert len(parse_slides(many)) == 60
    assert len(plain("x" * 5000)) == 600


def test_a_word_file_keeps_headings_lists_tables_and_emphasis():
    from docx import Document
    data = build_docx("Made-up meeting report", "# Summary\nThe **made-up** meeting was short.\n\n## Actions\n- send notes\n- book room\n\n"
                      "1. first\n2. second\n\n| Who | Task |\n|---|---|\n| Asha | notes |\n\n```\nprint('x')\n```\n")
    document = Document(io.BytesIO(data))
    text = [(p.style.name, p.text) for p in document.paragraphs]
    assert ("Title", "Made-up meeting report") in text and ("Heading 1", "Summary") in text and ("Heading 2", "Actions") in text
    assert ("List Bullet", "send notes") in text and ("List Number", "second") in text and ("Normal", "print('x')") in text
    assert any(run.bold and run.text == "made-up" for p in document.paragraphs for run in p.runs)
    assert [[c.text for c in row.cells] for row in document.tables[0].rows] == [["Who", "Task"], ["Asha", "notes"]]


def headers():
    admin = next(name for name, user in USERS.items() if user["role"] == "admin")
    return {"Authorization": "Basic " + base64.b64encode(f"{admin}:test-password-not-default".encode()).decode()}


def test_the_export_route_needs_a_login_and_returns_the_file_with_safe_headers():
    client = Client(app)
    body = {"kind": "pptx", "title": "Deck", "content": DECK}
    assert client.post("/api/chat/export", json=body).status_code == 401
    response = client.post("/api/chat/export", json=body, headers=headers())
    assert response.status_code == 200 and response.content[:2] == b"PK"
    from app.api.chat_intent import ExportRequest, chat_export  # the test client shows no headers: call the route itself
    direct = chat_export(ExportRequest(**body), {})
    assert direct.media_type.startswith("application/vnd.openxmlformats-officedocument.presentationml")
    assert direct.headers["x-content-type-options"] == "nosniff" and direct.headers["cache-control"] == "no-store"
    assert direct.headers["content-disposition"] == 'attachment; filename="export.pptx"'  # a fixed name: nothing the user typed reaches a header
    docx = client.post("/api/chat/export", json={"kind": "docx", "title": "Report", "content": "# Hi\ntext"}, headers=headers())
    assert docx.status_code == 200 and docx.content[:2] == b"PK"


def test_the_export_route_refuses_bad_requests():
    client = Client(app)
    for body in ({"kind": "exe", "content": "x"}, {"kind": "pptx", "content": ""}, {"kind": "pptx", "content": "x" * 200_001},
                 {"kind": "docx", "title": "t" * 201, "content": "x"}):
        assert client.post("/api/chat/export", json=body, headers=headers()).status_code == 422
    assert client.post("/api/chat/export", json={"kind": "pptx", "content": "   "}, headers=headers()).status_code == 422  # nothing to put in a file
