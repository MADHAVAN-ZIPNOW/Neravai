"""Small text helpers shared by the builder steps. Pure functions."""
import re
import unicodedata

ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)
TAMIL_DIGITS = {ord(c): str(i) for i, c in enumerate("௦௧௨௩௪௫௬௭௮௯")}
TAMIL_LETTER = "஀-௿"
WORD = re.compile(rf"[A-Za-z0-9{TAMIL_LETTER}]+")
PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")


def clean(text: str) -> str:
    """NFC form, no zero-width marks, tabs and odd spaces as plain spaces. Line breaks are kept."""
    text = unicodedata.normalize("NFC", text).translate(ZERO_WIDTH)
    return re.sub(r"[ \t   ]+", " ", text).strip()


def norm(text: str) -> str:
    """The form used to compare two pieces of text: lower case, Tamil digits as ASCII, single spaces, no dots."""
    text = unicodedata.normalize("NFC", text).translate(ZERO_WIDTH).translate(TAMIL_DIGITS).casefold()
    return " ".join(re.sub(r"[.,;:()\[\]{}'\"/\\-]", " ", text).split())


def words(text: str) -> list[str]:
    return WORD.findall(text)


def strip_placeholders(text: str) -> str:
    return PLACEHOLDER.sub(" ", text)


def is_tamil(text: str) -> bool:
    return any("஀" <= c <= "௿" for c in text)


def language_of(text: str) -> str:
    """'tamil', 'english' or 'mixed' from the share of Tamil letters among all letters."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "english"
    share = sum("஀" <= c <= "௿" for c in letters) / len(letters)
    return "tamil" if share > 0.6 else "english" if share < 0.1 else "mixed"
