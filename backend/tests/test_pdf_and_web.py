"""Project chat: reading PDFs, and asking the user before any web search or page. Invented text only."""
import asyncio

import pytest

fitz = pytest.importorskip("fitz")

from app.services import pdf_read, project_agent  # noqa: E402
from app.services.project_agent import Run, web_gate  # noqa: E402
from tests.test_docx_edit import run_with_app  # noqa: E402


def pdf_bytes(pages=3, text=True) -> bytes:
    document = fitz.open()
    for number in range(pages):
        page = document.new_page()
        if text:
            page.insert_text((72, 72), f"Order page {number + 1} in Crl.OP 77/2024")
    return document.tobytes()


def test_a_pdf_is_read_page_by_page_with_markers():
    text = pdf_read.read_text(pdf_bytes())
    assert text.startswith("(PDF, 3 pages)") and "--- Page 2 ---\nOrder page 2" in text


def test_only_the_asked_pages_are_read_and_a_cut_says_where_to_continue():
    only = pdf_read.read_text(pdf_bytes(5), "2-3")
    assert "Page 2" in only and "Page 3" in only and "Page 1 " not in only and "Page 4" not in only
    cut = pdf_read.read_text(pdf_bytes(5), None, limit=90)
    assert "cut before page" in cut and "read the rest with pages" in cut


@pytest.mark.parametrize("spec", ["x", "9-12", "0"])
def test_a_bad_page_spec_is_explained(spec):
    with pytest.raises(pdf_read.PdfError):
        pdf_read.read_text(pdf_bytes(3), spec)


def test_a_scanned_or_broken_pdf_is_explained_not_guessed():
    assert "no text layer" in pdf_read.read_text(pdf_bytes(2, text=False))
    with pytest.raises(pdf_read.PdfError):
        pdf_read.read_text(b"not a pdf")


def test_claude_reads_a_pdf_through_the_app_and_cannot_change_one():
    files = {"order.pdf": pdf_bytes()}
    result, seen = run_with_app(files, "read_file", {"path": "order.pdf", "pages": "1"})
    assert result["ok"] and "Order page 1" in result["text"] and "Page 2" not in result["text"]
    assert [e["tool"] for e in seen] == ["read_bytes"]
    for tool, args in (("edit_file", {"path": "order.pdf", "old_string": "a", "new_string": "b"}), ("write_file", {"path": "order.pdf", "content": "x"})):
        result, seen = run_with_app(files, tool, args)
        assert result["ok"] is False and seen == []


def ask_hook(run, name, tool_input):
    hook = web_gate(run)["PreToolUse"][0]
    return hook, hook.hooks[0]({"tool_name": name, "tool_input": tool_input}, "t1", None)


def gate(name, tool_input, allow):
    async def go():
        run, seen = Run("monika"), []

        async def app():
            event = await run.queue.get()
            seen.append(event)
            run.answer(event["id"], allow, "" if allow else "The user did not allow web access.")
        task = asyncio.create_task(app())
        hook, pending = ask_hook(run, name, tool_input)
        output = await pending
        await task
        return hook, output["hookSpecificOutput"], seen
    return asyncio.run(go())


def test_a_web_search_waits_for_the_user_and_shows_the_exact_query():
    hook, decision, seen = gate("WebSearch", {"query": "limitation period Article 226"}, allow=True)
    assert seen[0]["tool"] == "web_access" and seen[0]["args"] == {"kind": "search", "query": "limitation period Article 226"}
    assert decision["permissionDecision"] == "allow"
    assert hook.matcher == "WebSearch|WebFetch" and hook.on_failure == "block"


def test_a_page_fetch_shows_the_address_and_a_refusal_blocks_it():
    _, decision, seen = gate("WebFetch", {"url": "https://indiankanoon.org/doc/12345/", "prompt": "summarise"}, allow=False)
    assert seen[0]["args"] == {"kind": "fetch", "url": "https://indiankanoon.org/doc/12345/"}
    assert decision["permissionDecision"] == "deny" and "did not allow" in decision["permissionDecisionReason"]


def test_the_agent_gets_web_tools_only_with_the_gate_and_never_claude_codes_files_or_shell():
    options = project_agent.subscription_options("sonnet", "s", "low", tools=project_agent.WEB_TOOLS, hooks=web_gate(Run("monika")))
    assert options.tools == ["WebSearch", "WebFetch"] and "PreToolUse" in options.hooks
    assert not {"Bash", "Read", "Write", "Edit"} & set(options.allowed_tools)


def test_web_access_questions_are_checked_like_other_relayed_calls():
    assert project_agent.check_args("web_access", {"kind": "search", "query": "x"}) is None
    assert project_agent.check_args("web_access", {"kind": "search", "query": "x" * 3000}) is not None


def scanned(pages):
    """Fake OCR: records which pages were read and returns text with a confidence."""
    seen = []

    def ocr(path, number):
        assert path.endswith(".pdf") and open(path, "rb").read(4) == b"%PDF"  # the file really is there while OCR runs
        seen.append(number)
        return f"Scanned order text page {number}", 0.92
    return ocr, seen


def test_scanned_pages_are_read_by_ocr_and_marked_with_confidence():
    ocr, seen = scanned(2)
    text = pdf_read.read_text(pdf_bytes(2, text=False), ocr=ocr)
    assert seen == [1, 2]
    assert "--- Page 1 --- (read by OCR, confidence 92%)\nScanned order text page 1" in text


def test_weak_ocr_is_flagged_for_mistakes():
    text = pdf_read.read_text(pdf_bytes(1, text=False), ocr=lambda path, number: ("blurry words", 0.55))
    assert "confidence 55%; may contain mistakes" in text


def test_pages_with_a_real_text_layer_are_not_ocred():
    ocr, seen = scanned(3)
    text = pdf_read.read_text(pdf_bytes(3), ocr=ocr, garbled=lambda t: False)
    assert seen == [] and "Order page 1" in text and "OCR" not in text


def test_a_garbled_text_layer_is_replaced_by_ocr():
    ocr, seen = scanned(1)
    text = pdf_read.read_text(pdf_bytes(1), ocr=ocr, garbled=lambda t: True)
    assert seen == [1] and "Scanned order text page 1" in text and "Order page 1 in" not in text


def test_ocr_reads_a_limited_number_of_pages_and_names_the_rest():
    ocr, seen = scanned(12)
    text = pdf_read.read_text(pdf_bytes(12, text=False), ocr=ocr)
    assert len(seen) == pdf_read.MAX_OCR_PAGES
    assert "pages 9, 10, 11, 12 are scanned and were not read" in text
    more, seen_more = scanned(12)
    assert "Scanned order text page 12" in pdf_read.read_text(pdf_bytes(12, text=False), "9-12", ocr=more) and seen_more == [9, 10, 11, 12]


def test_ocr_that_is_missing_or_finds_nothing_is_explained():
    def missing(path, number):
        raise ImportError("pytesseract")
    assert "OCR is not available" in pdf_read.read_text(pdf_bytes(1, text=False), ocr=missing)
    assert "even with OCR" in pdf_read.read_text(pdf_bytes(1, text=False), ocr=lambda path, number: ("", 0.0))
    assert "even with OCR" in pdf_read.read_text(pdf_bytes(1, text=False), ocr=lambda path, number: (_ for _ in ()).throw(RuntimeError("x")))


def test_the_project_chat_reads_scanned_pdfs_with_the_pipelines_ocr(monkeypatch):
    ocr, seen = scanned(1)
    monkeypatch.setattr(pdf_read, "engine_ocr", ocr)
    monkeypatch.setattr(pdf_read, "engine_garbled", lambda t: False)
    result, _ = run_with_app({"scan.pdf": pdf_bytes(1, text=False)}, "read_file", {"path": "scan.pdf"})
    assert result["ok"] and "Scanned order text page 1" in result["text"] and seen == [1]


def test_ocr_tells_the_app_which_page_it_is_on():
    told = []
    pdf_read.read_text(pdf_bytes(3, text=False), ocr=scanned(3)[0], progress=told.append)
    assert told == ["Reading page 1 of 3 with OCR…", "Reading page 2 of 3 with OCR…", "Reading page 3 of 3 with OCR…"]
    told.clear()
    pdf_read.read_text(pdf_bytes(2), ocr=scanned(2)[0], garbled=lambda t: False, progress=told.append)
    assert told == []  # a page with real text is not slow


def test_progress_reaches_the_app_as_an_event_while_a_pdf_is_read(monkeypatch):
    ocr, _ = scanned(2)
    monkeypatch.setattr(pdf_read, "engine_ocr", ocr)
    monkeypatch.setattr(pdf_read, "engine_garbled", lambda t: False)

    async def go():
        run, events = Run("monika"), []

        async def app():
            while True:
                event = await run.queue.get()
                events.append(event)
                if event["type"] == "tool_request":
                    run.answer(event["id"], True, __import__("base64").b64encode(pdf_bytes(2, text=False)).decode())
        task = asyncio.create_task(app())
        result = await project_agent.dispatch(run, "read_file", {"path": "scan.pdf"})
        await asyncio.sleep(0.05)
        task.cancel()
        return result, events
    result, events = asyncio.run(go())
    assert result["ok"]
    assert [e["text"] for e in events if e["type"] == "progress"] == ["Reading page 1 of 2 with OCR…", "Reading page 2 of 2 with OCR…"]


def picture(kind="png") -> bytes:
    document = fitz.open()
    page = document.new_page(width=200, height=100)
    page.insert_text((20, 50), "Order text")
    return page.get_pixmap(dpi=72).tobytes(kind)


def test_a_picture_is_read_by_ocr_and_cannot_be_changed(monkeypatch):
    ocr, seen = scanned(1)
    monkeypatch.setattr(pdf_read, "engine_ocr", ocr)
    monkeypatch.setattr(pdf_read, "engine_garbled", lambda t: False)
    files = {"scan.png": picture(), "photo.jpg": picture("jpg")}
    for name in files:
        result, called = run_with_app(files, "read_file", {"path": name})
        assert result["ok"] and result["text"].startswith("(Picture, read by OCR)\n--- Page 1 --- (read by OCR") and [e["tool"] for e in called] == ["read_bytes"]
    for tool, args in (("edit_file", {"path": "scan.png", "old_string": "a", "new_string": "b"}), ("write_file", {"path": "scan.png", "content": "x"})):
        result, called = run_with_app(files, tool, args)
        assert result["ok"] is False and called == []
    assert seen == [1, 1]


def test_a_damaged_picture_is_explained():
    result, _ = run_with_app({"bad.png": b"not a picture"}, "read_file", {"path": "bad.png"})
    assert result["ok"] is False and "picture" in result["text"].lower()


def test_search_is_relayed_and_its_fields_are_checked():
    result, called = run_with_app({}, "search_files", {"query": "advance", "path": "drafts"})
    assert [e["tool"] for e in called] == ["search_files"]  # relayed unchanged to the app
    assert project_agent.check_args("search_files", {"query": "x", "path": "../x"}) is not None
    assert project_agent.check_args("search_files", {"query": "advance"}) is None


from app.services import legal_sites  # noqa: E402


@pytest.mark.parametrize("url, ok", [
    ("https://indiankanoon.org/doc/1/", True),
    ("https://www.indiankanoon.org/search/?q=bail", True),
    ("https://services.ecourts.gov.in/ecourtindia_v6/", True),
    ("http://indiankanoon.org/doc/1/", False),              # not https
    ("https://example.org/judgment", False),                # not a legal site
    ("https://indiankanoon.org.evil.com/doc/1", False),     # look-alike host
    ("https://evilindiankanoon.org/", False),
    ("https://user:pw@indiankanoon.org/", False),
    ("https://youtube.com/watch?v=1", False),
    ("not a url", False),
    ("", False),
])
def test_only_listed_legal_sites_can_be_opened(url, ok):
    assert legal_sites.url_allowed(url) is ok


def test_the_site_list_can_be_replaced_from_the_environment(monkeypatch):
    monkeypatch.setenv("PROJECT_AGENT_WEB_SITES", "example.org, Other.in")
    assert legal_sites.allowed_sites() == ("example.org", "other.in")
    assert legal_sites.url_allowed("https://example.org/x") and not legal_sites.url_allowed("https://indiankanoon.org/")


def test_a_page_outside_the_legal_sites_is_refused_without_asking_the_user():
    _, decision, seen = gate_without_answer("WebFetch", {"url": "https://example.org/shopping", "prompt": "x"})
    assert seen == [] and decision["permissionDecision"] == "deny" and "legal websites" in decision["permissionDecisionReason"]


def test_an_allowed_search_is_limited_to_the_legal_sites():
    _, decision, seen = gate("WebSearch", {"query": "bail conditions", "blocked_domains": []}, allow=True)
    assert decision["permissionDecision"] == "allow"
    assert decision["updatedInput"]["query"] == "bail conditions"
    assert decision["updatedInput"]["allowed_domains"] == list(legal_sites.DEFAULT_SITES)


def gate_without_answer(name, tool_input):
    async def go():
        run = Run("monika")
        hook = web_gate(run)["PreToolUse"][0]
        output = await hook.hooks[0]({"tool_name": name, "tool_input": tool_input}, "t1", None)
        seen = []
        while not run.queue.empty():
            seen.append(run.queue.get_nowait())
        return hook, output["hookSpecificOutput"], seen
    return asyncio.run(go())


def test_find_on_computer_is_a_relayed_tool_whose_answer_comes_from_the_user():
    result, called = run_with_app({}, "find_on_computer", {"query": "bail petition ravi"})
    assert "find_on_computer" in project_agent.TOOLS and project_agent.check_args("find_on_computer", {"query": "bail petition ravi"}) is None


def test_the_agent_can_start_with_no_folder_and_is_told_to_find_first():
    from app.services.project_agent import SYSTEM
    assert "find_on_computer" in SYSTEM and "confirms the right one" in SYSTEM
    text = SYSTEM.format(folder="no folder is chosen yet, so only find_on_computer works until a file is confirmed")
    assert "no folder is chosen yet" in text
