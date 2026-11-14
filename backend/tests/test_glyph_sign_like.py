from collections import Counter

from app.pipeline import glyph_learning as g

KEY = ("F", "\x82")


def test_consonant_with_dot_survives_the_sign_like_filter():
    """\x82 always follows a consonant in மற்றும், so it looked like a vowel sign and its true meaning ற் was dropped."""
    words = {KEY: Counter({"ற்": 4, "ய": 2, "ி": 1})}
    g.restrict_to_signs(words, [KEY])
    assert set(words[KEY]) == {"ற்", "ி"}  # plain-letter OCR noise (ய) still removed


def test_plain_letters_are_still_dropped_for_vowel_sign_symbols():
    words = {KEY: Counter({"ய": 3, "ம": 2, "ு": 5})}
    g.restrict_to_signs(words, [KEY])
    assert set(words[KEY]) == {"ு"}


def test_pulli_meaning_is_chosen_once_it_survives():
    words = {KEY: Counter({"ற்": 4})}
    times = {KEY: Counter({"ற்": 517})}
    g.restrict_to_signs(words, [KEY])
    mapping, _evidence = g.choose(words, times)
    assert mapping[KEY] == "ற்"


def test_other_symbols_are_not_touched():
    other = ("F", "{")
    words = {other: Counter({"ய": 3})}
    g.restrict_to_signs(words, [KEY])
    assert words[other] == Counter({"ய": 3})
