"""A sentence that runs across a page break stays in one piece, and its chunk covers both pages."""
from app.pipeline.chunk_stage import split_sections
from app.pipeline.chunker import ChunkLimits, chunk_section, continues_sentence, to_chunk_dict

SECTION = {"section_kind": "GROUNDS", "section_title": "GROUNDS:"}
FIRST = "The Petitioner husband is ready and willing to obey any"
SECOND = "order passed by this Hon\u2019ble Court if the detenue is granted leave under the rules."


def block(text, page, kind="paragraph", number=None):
    return {"block_type": kind, "page_number": page, "paragraph_number": number, "text": text, **SECTION}


def units_of(blocks):
    return split_sections(blocks)[0][1]


def test_the_two_halves_of_a_sentence_become_one_piece_spanning_both_pages():
    units = units_of([block(FIRST, 4), block(SECOND, 5)])
    assert len(units) == 1
    assert units[0].text == f"{FIRST} {SECOND}" and units[0].page == 4 and units[0].end_page == 5


def test_a_chunk_made_from_it_cites_both_pages():
    units = units_of([block(FIRST, 4), block(SECOND, 5)])
    count = lambda text: len(text.split())  # noqa: E731
    pieces = chunk_section(units, count, ChunkLimits(10, 100, 130, 160, 40))[0]
    chunk = to_chunk_dict(pieces, "GROUNDS:", count)
    assert (chunk["start_page"], chunk["end_page"]) == (4, 5)


def test_nothing_is_joined_when_the_first_half_is_a_finished_sentence():
    assert len(units_of([block("The matter is closed.", 4), block("order passed by this court", 5)])) == 2


def test_nothing_is_joined_when_the_next_page_starts_a_new_sentence_or_paragraph():
    assert len(units_of([block(FIRST, 4), block("Order passed by this court.", 5)])) == 2
    assert len(units_of([block(FIRST, 4), block("order passed by this court", 5, number="7")])) == 2


def test_nothing_is_joined_across_a_gap_of_pages_or_into_a_table():
    assert len(units_of([block(FIRST, 4), block(SECOND, 7)])) == 2
    assert len(units_of([block("| a | b |", 4, kind="table"), block(SECOND, 5)])) == 2


def test_the_rule_in_one_line():
    assert continues_sentence("ready and willing to obey any", "order passed by")
    assert not continues_sentence("ready and willing.", "order passed by")
    assert not continues_sentence("ready and willing to obey any", "Order passed by")
