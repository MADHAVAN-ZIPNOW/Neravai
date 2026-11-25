"""Script-based language of a piece of text: Tamil ('ta'), English ('en'), or 'mixed'. Deterministic, no model.

Legal Tamil often carries a few Latin tokens (H.M.O.P., W.P., years), so a small Latin share still counts as Tamil, and the reverse."""
from typing import Tuple

TAMIL_START, TAMIL_END = 0x0B80, 0x0BFF
MIXED_BAND = (0.10, 0.90)   # Tamil share of all letters: below -> English, above -> Tamil, between -> mixed


def script_counts(text: str) -> Tuple[int, int]:
    """(Tamil letters, Latin letters)."""
    tamil = sum(1 for ch in text if TAMIL_START <= ord(ch) <= TAMIL_END and ch.isalpha())
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return tamil, latin


def detect_language(text: str) -> str:
    """'ta', 'en' or 'mixed'; 'en' for text with no letters at all (the schema has only these three values)."""
    tamil, latin = script_counts(text)
    total = tamil + latin
    if total == 0:
        return "en"
    share = tamil / total
    if share >= MIXED_BAND[1]:
        return "ta"
    if share <= MIXED_BAND[0]:
        return "en"
    return "mixed"


def combine(languages) -> str:
    """The language of something seen in several texts: one value if they agree, else 'mixed'."""
    unique = set(languages)
    if not unique:
        return "en"
    return unique.pop() if len(unique) == 1 else "mixed"
