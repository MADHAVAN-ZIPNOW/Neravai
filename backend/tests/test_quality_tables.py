"""A5 step 3: table-aware context. Structure recovered with ingestion's own rule, every document line verbatim, notes clearly from the code,
nothing invented, oversized tables cut to relevant rows, unrecoverable tables not presented as tables, and table claims tied to their row."""
from app.rag.models import RagContext, RagRequest
from app.rag.quality.eval.corpus import SCHEDULE, big_table
from app.rag.quality.prepare import EvidencePreparer
from app.rag.quality.settings import QualitySettings
from app.rag.quality.tables import parse_table, render_table, render_unrecovered, select_rows
from tests.rag_answer_helpers import FakeLlm, ask, candidate, claim, model_json, scope, service, settings

ON = settings(quality=QualitySettings(table_context_enabled=True))
RAGGED = SCHEDULE + "\n81 | 1.00 | Murugan | Panruti | extra cell"


def document_lines(text):
    return [line for line in text.split("\n") if not line.startswith("[")]


def test_the_header_columns_and_rows_are_recovered_verbatim():
    table = parse_table(SCHEDULE)
    assert table.header == "Survey No | Extent (Acres) | Owner | Village" and table.columns == 4
    assert table.rows == SCHEDULE.split("\n")[1:] and table.ragged == []


def test_rows_that_do_not_line_up_are_kept_apart_not_forced_into_columns():
    table = parse_table(RAGGED)
    assert table.ragged == ["81 | 1.00 | Murugan | Panruti | extra cell"] and len(table.rows) == 4
    rendered = render_table(table, "extent", 50, "SCHEDULE", 6)
    assert "[Rows below do not line up with the columns; read each one only as written.]\n81 | 1.00 | Murugan | Panruti | extra cell" in rendered


def test_every_document_line_of_the_rendering_is_an_original_line_and_no_label_is_invented():
    rendered = render_table(parse_table(SCHEDULE), "extent of survey 79", 50, "SCHEDULE OF PROPERTY", 6)
    original = set(SCHEDULE.split("\n"))
    assert all(line in original for line in document_lines(rendered))
    assert rendered.split("\n")[0] == "[TABLE: SCHEDULE OF PROPERTY, page 6. 4 columns, 4 rows.]"
    assert "Column" not in rendered and "79 | 3.25 | Kumar | Cuddalore" in rendered.split("\n")  # a row stays one line: no cells mixed


def test_an_oversized_table_keeps_its_header_the_matching_rows_and_the_totals():
    table = parse_table(big_table())
    rendered = render_table(table, "What crop is grown in survey number 117?", 12, "ADANGAL EXTRACT", 7)
    lines = rendered.split("\n")
    assert lines[1] == "Patta No | Survey No | Extent (Acres) | Crop" and "1017 | 117 | 2.70 | Sugarcane" in lines and "Total | - | 76.50 | -" in lines
    assert "Showing 2 of 31 rows" in lines[0] and len(lines) == 4
    assert select_rows(table.rows, "nothing matches here", 5) == table.rows[:4] + [table.rows[-1]]  # no match: the first rows and the total


def test_tables_whose_structure_cannot_be_trusted_are_not_presented_as_tables():
    assert parse_table("just one line | with a pipe") is None
    assert parse_table("12 | 13 | 14\n15 | 16 | 17") is None  # no header row
    assert parse_table("Name | Age\nRaja | 40 | x\nKumar | 30 | y | z\nSelvi") is None  # most rows do not match the header
    prepared = EvidencePreparer(ON).prepare(candidate(1, "12 | 13 | 14\n15 | 16 | 17"), "q", {})
    assert prepared.table is False and prepared.text.startswith("[TEXT FROM A TABLE WHOSE COLUMNS COULD NOT BE RECOVERED")
    assert render_unrecovered("a | b").endswith("a | b")


def test_table_context_is_off_by_default_and_leaves_the_text_unchanged():
    assert QualitySettings().table_context_enabled is False
    prepared = EvidencePreparer(settings()).prepare(candidate(1, SCHEDULE), "q", {})
    assert prepared.text == SCHEDULE and prepared.table is False


# ---- in the answer path ----

QUESTION = "What is the extent of survey number 79 in the schedule?"
TABLE = candidate(1, SCHEDULE, section="SCHEDULE OF PROPERTY", pages=(6, 6))


def test_a_table_claim_cites_its_chunk_and_the_exact_row():
    llm = FakeLlm(model_json([claim("Survey 79 has an extent of 3.25 acres.", ["S1"], "79 | 3.25 | Kumar | Cuddalore")]))
    result = ask(service((TABLE,), llm, config=ON), QUESTION)
    assert result.status == "answered" and result.citations[0].chunk_id == 1 and result.citations[0].quotes == ["79 | 3.25 | Kumar | Cuddalore"]
    prompt = llm.calls[0][0][1]["content"]
    assert "[TABLE: SCHEDULE OF PROPERTY, page 6. 4 columns, 4 rows.]" in prompt


def test_a_claim_that_mixes_cells_from_different_rows_is_dropped():
    mixed = claim("Survey 79 has an extent of 4.50 acres.", ["S1"], "79 | 3.25 | Kumar | Cuddalore")  # 4.50 is in row 78, not in the quoted row
    result = ask(service((TABLE,), FakeLlm(model_json([mixed])), config=ON), QUESTION)
    assert result.answer is None and result.verdict.reasons == ("not_grounded",)


def test_with_table_context_off_the_a3_check_still_needs_numbers_from_the_source():
    invented = claim("Survey 79 has an extent of 5.75 acres.", ["S1"], "79 | 3.25 | Kumar | Cuddalore")
    assert ask(service((TABLE,), FakeLlm(model_json([invented]))), QUESTION).answer is None


def test_a_quote_that_includes_a_code_note_is_not_original_text_and_is_rejected():
    noted = claim("The schedule has 4 columns.", ["S1"], "[TABLE: SCHEDULE OF PROPERTY, page 6. 4 columns, 4 rows.]")
    result = ask(service((TABLE,), FakeLlm(model_json([noted])), config=ON), QUESTION)
    assert result.answer is None


def test_the_evidence_item_keeps_the_original_chunk_and_its_identity():
    from app.rag.models import RagContext
    svc = service((TABLE,), FakeLlm(model_json()), config=ON)
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    (item,) = ctx.evidence.items
    assert item.table and item.original_text == SCHEDULE and item.text != SCHEDULE
    assert (item.chunk_id, item.page_start, item.section_title) == (1, 6, "SCHEDULE OF PROPERTY")
    assert "Kumar" not in repr(item)
