from app.pipeline.chunker import ChunkLimits, Unit, chunk_section, split_sentences, to_chunk_dict
from app.pipeline.script_sanity import check_script_sanity
from app.pipeline.structure_rules import heading_kind, paragraph_number
from app.pipeline.text_clean import clean_page_text, find_repeated_lines, fix_hyphenation


def words(text: str) -> int:
    return len(text.split())


def test_repeated_header_and_page_number_removed_but_content_kept():
    pages = [f"IN THE HIGH COURT OF MADRAS\nW.P. No. 123/2024\nPara {i} body text here.\n- {i} -" for i in range(1, 6)]
    repeated = find_repeated_lines(pages)
    cleaned = clean_page_text(pages[2], repeated)
    assert "HIGH COURT" not in cleaned
    assert "- 3 -" not in cleaned
    assert "body text here" in cleaned


def test_case_number_survives_when_not_repeated():
    cleaned = clean_page_text("The petitioner filed W.P. No. 4567/2023 on 12.03.2023.", set())
    assert "W.P. No. 4567/2023" in cleaned and "12.03.2023" in cleaned


def test_hyphenation_and_paragraph_repair():
    assert fix_hyphenation("the respon-\ndent filed") == "the respondent filed"
    text = "1. The petitioner is a\nresident of Chennai.\n2. The respondent\nis a bank."
    cleaned = clean_page_text(text, set())
    assert cleaned.split("\n\n") == [
        "1. The petitioner is a resident of Chennai.",
        "2. The respondent is a bank.",
    ]


def test_tamil_text_preserved():
    tamil = "மனுதாரர் சென்னையில் வசிக்கிறார்."
    assert clean_page_text(tamil, set()) == tamil


def test_sentence_split_protects_abbreviations_dates_citations():
    text = "Mr. A. Kumar filed W.P. No. 12/2020 on 12.03.2020. The court heard it. Rs. 5.50 was paid."
    sentences = split_sentences(text)
    assert len(sentences) == 3
    assert sentences[0].endswith("12.03.2020.")


def test_script_sanity_flags_legacy_font_gibberish_but_not_normal_text():
    legacy = " ".join(["ghpf;fk;", "tof;fhW;wpa", "ePjpkd;wk;", "ghJ[hg;G"] * 12)
    assert check_script_sanity(legacy) is not None
    normal_english = "The petitioner submits that the order passed by the lower court is illegal and arbitrary. " * 3
    assert check_script_sanity(normal_english) is None
    tamil = "மனுதாரர் நீதிமன்றத்தில் மனு தாக்கல் செய்தார் என்பது உண்மை. " * 4
    assert check_script_sanity(tamil) is None


def test_heading_detection_english_and_tamil():
    assert heading_kind("PRAYER") == "PRAYER"
    assert heading_kind("1. Grounds") == "GROUNDS"
    assert heading_kind("ANNEXURE P-1") == "ANNEXURE"
    assert heading_kind("வேண்டுகோள்") == "PRAYER"
    assert heading_kind("Annexure P-1 is the copy of the order dated 12.03.2020 passed by the court") is None
    assert paragraph_number("12. The petitioner") == "12"


def make_units(count_paragraphs: int, words_each: int = 60) -> list:
    return [Unit(" ".join(f"w{p}x{i}" for i in range(words_each)) + ".", page=1 + p // 5, para=str(p + 1))
            for p in range(count_paragraphs)]


def test_chunks_respect_limits_overlap_and_pages():
    limits = ChunkLimits()
    chunks = chunk_section(make_units(40), words, limits)
    assert len(chunks) > 3
    for pieces in chunks:
        chunk = to_chunk_dict(pieces, "FACTS", words)
        assert chunk["token_count"] <= limits.max_tokens
        assert chunk["start_page"] <= chunk["end_page"]
    assert any(p.overlap for p in chunks[1])
    assert sum(p.tokens for p in chunks[1] if p.overlap) <= limits.overlap_max


def test_tiny_section_becomes_single_chunk_and_hash_is_stable():
    chunks = chunk_section([Unit("Short prayer text.", 3, "1")], words, ChunkLimits())
    assert len(chunks) == 1
    a = to_chunk_dict(chunks[0], "PRAYER", words)
    b = to_chunk_dict(chunks[0], "PRAYER", words)
    assert a["content_hash"] == b["content_hash"] and a["start_page"] == 3


def test_table_split_repeats_header_and_never_exceeds_limit():
    rows = ["Name | Amount"] + [f"Person {i} | {i * 100}" for i in range(400)]
    chunks = chunk_section([Unit("\n".join(rows), 2, None, is_table=True)], words, ChunkLimits())
    assert len(chunks) > 1
    for pieces in chunks:
        assert pieces[0].text.startswith("Name | Amount")
        assert sum(p.tokens for p in pieces) <= 500


def test_giant_sentence_is_hard_split_at_whitespace():
    giant = " ".join(f"word{i}" for i in range(1500))
    chunks = chunk_section([Unit(giant, 1)], words, ChunkLimits())
    assert len(chunks) >= 3
    assert all(sum(p.tokens for p in c) <= 500 for c in chunks)
