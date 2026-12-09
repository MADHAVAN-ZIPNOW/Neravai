"""Word files in the project chat: reading, one exact edit that keeps formatting, and the relay steps around it. Invented text only."""
import asyncio
import base64
import hashlib
import io

import pytest
from docx import Document

from app.services import docx_edit
from app.services.project_agent import Run, dispatch


def sample() -> bytes:
    document = Document()
    document.add_heading("Petition", 1)
    paragraph = document.add_paragraph()
    paragraph.add_run("Petitioner: ").bold = True
    paragraph.add_run("Ravi of Chennai")
    document.add_paragraph("The respondent is Kumar.")
    document.add_paragraph("Kumar again.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Court"
    table.cell(0, 1).text = "Madras High Court"
    document.sections[0].header.paragraphs[0].text = "IN THE HIGH COURT"
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def test_text_comes_out_in_order_with_tables():
    assert docx_edit.read_text(sample()).splitlines()[:2] == ["Petition", "Petitioner: Ravi of Chennai"]
    assert "Court | Madras High Court" in docx_edit.read_text(sample())


def test_an_edit_across_two_formats_keeps_the_formatting_of_the_rest():
    changed = Document(io.BytesIO(docx_edit.replace_once(sample(), "Petitioner: Ra", "Respondent: Ka")))
    runs = changed.paragraphs[1].runs
    assert changed.paragraphs[1].text == "Respondent: Kavi of Chennai"
    assert runs[0].bold is True and runs[1].bold is None


def test_table_and_header_text_can_be_edited():
    assert "Court | Karnataka High Court" in docx_edit.read_text(docx_edit.replace_once(sample(), "Madras", "Karnataka"))
    header = Document(io.BytesIO(docx_edit.replace_once(sample(), "IN THE HIGH", "IN THE SUPREME"))).sections[0].header.paragraphs[0].text
    assert header == "IN THE SUPREME COURT"


@pytest.mark.parametrize("old, message", [("Kumar", "2 times"), ("nothing like this", "not found"), ("a\nb", "one paragraph"), ("", "empty")])
def test_unclear_edits_are_refused_and_explained(old, message):
    with pytest.raises(docx_edit.DocxError, match=message):
        docx_edit.replace_once(sample(), old, "x")


def test_a_file_that_is_not_a_docx_is_refused():
    with pytest.raises(docx_edit.DocxError):
        docx_edit.read_text(b"not a zip at all")


def test_a_new_document_has_headings_and_paragraphs():
    text = docx_edit.read_text(docx_edit.new_document("# Notice\nFirst line\nSecond line"))
    assert text == "Notice\nFirst line\nSecond line"


def run_with_app(files, tool, args, allow=True):
    """Claude's tool call, with a fake desktop app holding `files` (path -> bytes). Returns (result, requests the app saw)."""
    async def go():
        run, seen = Run("monika"), []

        async def app():
            while True:
                event = await run.queue.get()
                if event["type"] != "tool_request":
                    continue
                seen.append(event)
                path, name = event["args"].get("path"), event["tool"]
                if name == "read_bytes":
                    run.answer(event["id"], path in files, base64.b64encode(files[path]).decode() if path in files else "not found")
                elif name in ("list_files", "search_files", "find_on_computer"):
                    run.answer(event["id"], True, "plea.docx (10 bytes, Word)")
                    return
                elif not allow:
                    run.answer(event["id"], False, "The user did not allow this change, so nothing was done.")
                else:
                    files[path] = base64.b64decode(event["args"]["data"])
                    run.answer(event["id"], True, "saved")
                    return
        task = asyncio.create_task(app())
        result = await dispatch(run, tool, args)
        task.cancel()
        return result, seen
    return asyncio.run(go())


def test_reading_a_docx_gives_claude_its_text():
    result, seen = run_with_app({"plea.docx": sample()}, "read_file", {"path": "plea.docx"})
    assert result["ok"] and result["text"].startswith("Petition\nPetitioner: Ravi of Chennai")
    assert [e["tool"] for e in seen] == ["read_bytes"]


def test_editing_a_docx_reads_then_asks_the_app_to_save_with_the_hash_of_what_was_read():
    original = sample()
    files = {"plea.docx": original}
    result, seen = run_with_app(files, "edit_file", {"path": "plea.docx", "old_string": "Ravi of", "new_string": "Kumar of"})
    assert result == {"ok": True, "text": "saved"}
    assert [e["tool"] for e in seen] == ["read_bytes", "edit_docx"]
    assert seen[1]["args"]["base_hash"] == hashlib.sha256(original).hexdigest()
    assert seen[1]["args"]["old_string"] == "Ravi of"  # what the permission popup shows
    assert "Kumar of Chennai" in docx_edit.read_text(files["plea.docx"])


def test_a_refused_docx_edit_changes_nothing():
    original = sample()
    files = {"plea.docx": original}
    result, _ = run_with_app(files, "edit_file", {"path": "plea.docx", "old_string": "Ravi of", "new_string": "Kumar of"}, allow=False)
    assert result["ok"] is False and files["plea.docx"] == original


def test_an_unmatched_docx_edit_never_reaches_the_save_step():
    result, seen = run_with_app({"plea.docx": sample()}, "edit_file", {"path": "plea.docx", "old_string": "zzz", "new_string": "y"})
    assert result["ok"] is False and [e["tool"] for e in seen] == ["read_bytes"]


def test_write_file_on_a_docx_creates_a_new_word_file_from_the_text():
    files = {}
    result, seen = run_with_app(files, "write_file", {"path": "drafts/notice.docx", "content": "# Notice\nHello"})
    assert result["ok"] and [e["tool"] for e in seen] == ["create_docx"]
    assert docx_edit.read_text(files["drafts/notice.docx"]) == "Notice\nHello"


def test_text_files_are_relayed_unchanged():
    result, seen = run_with_app({}, "list_files", {"path": ""}, allow=True)
    assert [e["tool"] for e in seen] == ["list_files"]
