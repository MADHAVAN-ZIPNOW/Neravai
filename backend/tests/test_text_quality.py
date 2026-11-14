"""Text-quality and legacy-Tamil tests. Samples come from real case files (see the dashboard's Compare tab)."""
from app.pipeline.chunker import ChunkLimits, Unit, chunk_section, find_table_header
from app.pipeline.layout_stage import tidy_table
from app.pipeline.legacy_tamil import apply_encoding, convert_legacy_tamil
from app.pipeline.text_quality import assess, tamil_token_is_valid

ENGLISH = ("Government of Tamil Nadu e-Court Fee District : Cuddalore Establishment : District Munsif Court, "
           "Panruti The authenticity of this receipt should be verified. This receipt is required to be locked.")
MIXED_REAL = "மனுதாரர் சென்னையில் வசிக்கிறார். The petitioner is a resident of Chennai and filed this petition."
BAMINI_TITLE = "Rj;j tpw;fpiuag; gj;jpuk;"
BAMINI_LINE = "fPNo nrhj;ij tptupf;fg;gl;Ls;s nrhj;ij ehs; Njjpapy; vd;Dila kfd; Mfpa"
BROKEN_FONT_TABLE = "| ©ல எz | உyப\u008E¾º எz | பைழய ©ல எz - உyப\u008E¾º எz | ப\u0094தி | அர\u0098 - ரய{¢வா¾ | நில{தி} வைக |"


def test_clean_english_is_ok():
    assert assess(ENGLISH).verdict == "ok"


def test_clean_mixed_tamil_and_english_is_ok():
    quality = assess(MIXED_REAL)
    assert quality.verdict == "ok"
    assert quality.tamil_tokens >= 2 and quality.latin_tokens >= 5


def test_old_font_tamil_is_garbled():
    assert assess(BAMINI_TITLE).verdict == "garbled"
    assert assess(BAMINI_LINE).verdict == "garbled"


def test_tamil_letters_mixed_with_latin_symbols_is_garbled():
    quality = assess(BROKEN_FONT_TABLE)
    assert quality.verdict == "garbled"
    assert quality.score < 0.5


def test_tamil_spelling_rules():
    assert tamil_token_is_valid("மாவட்டம்")
    assert tamil_token_is_valid("கொடுத்தேன்")
    assert not tamil_token_is_valid("ாகம")  # a vowel sign cannot start a word
    assert not tamil_token_is_valid("க்்")  # two viramas in a row


def test_bamini_title_converts_to_real_tamil():
    converted = convert_legacy_tamil(BAMINI_TITLE)
    assert converted is not None and converted.encoding == "bamini"
    assert converted.text == "சுத்த விற்கிரையப் பத்திரம்"
    assert converted.after.verdict == "ok"


def test_conversion_leaves_english_untouched():
    text = "Sale Deed executed at Panruti. " + BAMINI_LINE
    fixed = apply_encoding(text, "bamini")
    assert fixed.startswith("Sale Deed executed at Panruti.")
    assert "nrhj;ij" not in fixed and "விவரிக்கப்பட்டுள்ள" in fixed


def test_english_name_inside_legacy_line_is_kept():
    fixed = apply_encoding("nrhj;ij Chidambaram ehs; Njjpapy;", "bamini")
    assert "Chidambaram" in fixed


def test_healthy_text_is_not_converted():
    assert convert_legacy_tamil(ENGLISH) is None
    assert convert_legacy_tamil(MIXED_REAL) is None


def test_unconvertible_garbage_is_not_pretended_to_be_fixed():
    assert convert_legacy_tamil(BROKEN_FONT_TABLE) is None


def test_table_tidy_drops_empty_columns_and_rows():
    rows = [["", "Name", "", "Rs"], ["", "", "", ""], ["", "Siva", "", "150"]]
    assert tidy_table(rows) == [["Name", "Rs"], ["Siva", "150"]]


def test_table_header_found_and_numbers_are_not_a_header():
    table = "| AREG EXTRACT |\n| S.No | Name | Extent |\n| 1 | Siva | 4.50 |"
    assert find_table_header(table) == "| S.No | Name | Extent |"
    assert find_table_header("| 2 | 6 | 2/6 | 8.50 | 0 |") is None


def test_table_continued_on_next_page_gets_its_header_back():
    count = lambda text: len(text.split())  # noqa: E731
    first = Unit("| S.No | Name | Extent |\n| 1 | Siva | 4.50 |", 1, is_table=True)
    header = find_table_header(first.text)
    second = Unit("| 2 | Raman | 3.25 |\n| 3 | Kumar | 1.10 |", 2, is_table=True, table_header=header)
    chunks = chunk_section([first, second], count, ChunkLimits())
    text = "\n".join("\n".join(p.text for p in chunk) for chunk in chunks)
    assert text.count("| S.No | Name | Extent |") == 2  # once on each page's rows


def test_short_title_page_converts_even_though_it_is_too_short_for_ocr():
    from app.pipeline.extract_stage import pdf_page_record

    raw = {"number": 1, "text": BAMINI_TITLE, "width": 595, "height": 842,
           "blocks": [{"kind": "text", "bbox": [0, 0, 100, 20], "text": BAMINI_TITLE}]}
    record = pdf_page_record(raw, "bamini")
    assert record["needs_ocr"] is False
    assert record["text"] == "சுத்த விற்கிரையப் பத்திரம்"
    assert record["raw_blocks"]["converted_encoding"] == "bamini"


def test_old_font_name_next_to_legacy_words_is_converted():
    fixed = apply_encoding("சாட்சிகள் : 1. jzpfhryk; jh/ngh.uhR, nef;261", "bamini")
    assert "jzpfhryk" not in fixed
