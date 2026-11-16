"""A DOCX paragraph with soft line breaks (Shift+Enter) must become one paragraph per line, so numbered clauses and
the prayer are not read as a single block. Found on a public sample divorce petition (28 breaks in one paragraph)."""
import io

from docx import Document

from app.petition.builder.extract import _docx_paras
from app.petition.builder.segment import split_sections


def _docx_with_breaks(lines: list[str]) -> bytes:
    document = Document()
    run = document.add_paragraph().add_run(lines[0])
    for line in lines[1:]:
        run.add_break()
        run.add_text(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_soft_line_breaks_become_separate_paragraphs() -> None:
    data = _docx_with_breaks(["BEFORE MARRIAGE", "2. That the parties could not adjust.", "3. That the petition is not collusive."])
    texts = [p.text for p in _docx_paras(data).paras]
    assert texts == ["BEFORE MARRIAGE", "2. That the parties could not adjust.", "3. That the petition is not collusive."]


def test_numbered_clauses_are_not_swallowed_by_a_later_prayer_word() -> None:
    lines = ["IN THE COURT OF THE FAMILY JUDGE", "Asha - Petitioner", "PETITION UNDER SECTION 13 OF THE HINDU MARRIAGE ACT",
             "1. That the parties married.", "2. That the court has jurisdiction as prayed for.", "PRAYER",
             "It is prayed that the marriage be dissolved."]
    kinds = [s.kind for s in split_sections(_docx_paras(_docx_with_breaks(lines)).paras)]
    assert kinds.count("clause") >= 2
    assert kinds.count("prayer") == 1
