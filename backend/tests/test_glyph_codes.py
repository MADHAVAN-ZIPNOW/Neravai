"""Symbol-font PDFs: decoding what was learned, and the safety nets around it."""
from app.pipeline.glyph_codes import SymbolFont, cell_text, decode_chars, decode_word, reorder_prefix_vowels
from app.pipeline.glyph_learning import align
from app.pipeline.text_quality import UNDECODED_MARK, assess

FONT = "CIDFont+F3"
LEARNED = SymbolFont(fonts=[FONT], mapping={
    (FONT, "{"): "த்", (FONT, "¢"): "து", (FONT, "¾"): "ரி", (FONT, "z"): "ண்", (FONT, "©"): "பு",
    (FONT, "\x93"): "ீ", (FONT, "\x81"): "ர்"})


def test_symbols_decode_to_the_words_the_file_shows():
    assert decode_word(FONT, "ரய{¢வா¾", LEARNED) == "ரயத்துவாரி"
    assert decode_word(FONT, "எz", LEARNED) == "எண்"
    assert decode_word(FONT, "த\x93\x81ைவ", LEARNED) == "தீர்வை"


def test_prefix_vowels_move_after_their_consonant():
    assert reorder_prefix_vowels("ெமா{த") == "மொ{த"
    assert reorder_prefix_vowels("ைபெஹ") == "பைஹெ"
    assert reorder_prefix_vowels("ேகா") == "கோ"


def test_english_text_is_never_touched():
    assert decode_chars("CIDFont+F1", list("Taluk: Panruti {z}"), LEARNED) == "Taluk: Panruti {z}"
    assert decode_word(FONT, "Cuddalore", LEARNED) != "Cuddalore"  # inside the Tamil font its letters are codes ...
    assert decode_word("CIDFont+F1", "Cuddalore", LEARNED) == "Cuddalore"  # ... but other fonts are left alone


def test_a_symbol_without_a_meaning_leaves_a_visible_mark_and_makes_the_text_doubtful():
    decoded = decode_word(FONT, "ப¼", LEARNED)
    assert UNDECODED_MARK in decoded
    quality = assess("மொத்த தீர்வை நிலத்தின் வகை " + decoded + " ஆதாரம் பாசன")
    assert quality.verdict == "suspect" and "could not be decoded" in " ".join(quality.reasons)


def test_a_word_lines_up_with_its_ocr_reading_and_each_symbol_gets_its_meaning():
    assert align("ரய{¢வா¾", "ரயத்துவாரி") == [("{", "த்"), ("¢", "து"), ("¾", "ரி")]
    assert align("எz", "எண்") == [("z", "ண்")]


def test_a_reading_that_does_not_fit_the_word_is_ignored():
    assert align("ரய{¢வா¾", "அகஙசடணத") is None


def test_table_cell_text_uses_the_words_inside_the_cell_in_reading_order():
    words = [((10, 10, 30, 20), "புல"), ((35, 10, 55, 20), "எண்"), ((10, 40, 30, 50), "49-23"), ((200, 10, 220, 20), "வெளியே")]
    assert cell_text(words, (0, 0, 100, 30)) == "புல எண்"
    assert cell_text(words, (0, 30, 100, 60)) == "49-23"


def test_learned_font_survives_being_saved_with_the_job():
    again = SymbolFont.from_json(LEARNED.to_json())
    assert again.mapping == LEARNED.mapping and again.fonts == LEARNED.fonts
