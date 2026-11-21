"""Text comparison helpers for verification: tolerant of spacing, case and quote style, strict about words and numbers."""
import re
import unicodedata
from typing import List, Set

ZERO_WIDTH = dict.fromkeys(map(ord, "​⁠﻿"))
QUOTES_AND_DASHES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})
TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
ELLIPSIS = re.compile(r"\.{3,}|…")
MIN_FRAGMENT_CHARS = 4
MIN_NUMBER_DIGITS = 2  # a lone digit ("1", "5") is too common to prove anything


def normalize(text: str) -> str:
    """NFC, no zero-width characters, straight quotes and dashes, one space between words, lower case."""
    text = unicodedata.normalize("NFC", text).translate(ZERO_WIDTH).translate(QUOTES_AND_DASHES)
    return " ".join(text.split()).casefold()


def quote_fragments(quote: str) -> List[str]:
    """A quote may skip text with an ellipsis; each part between ellipses must itself be an exact excerpt."""
    return [fragment for fragment in (normalize(part) for part in ELLIPSIS.split(quote)) if fragment]


def quote_is_in(quote: str, source_text: str, min_chars: int) -> bool:
    fragments = quote_fragments(quote)
    if not fragments or sum(len(fragment) for fragment in fragments) < min_chars:
        return False
    haystack = normalize(source_text)
    return all(len(fragment) >= MIN_FRAGMENT_CHARS and fragment in haystack for fragment in fragments)


def number_runs(text: str) -> Set[str]:
    """Every run of digits with at least two digits (Tamil digits count as the same digits): 12.03.2023 gives 12, 03, 2023."""
    return {run for run in re.findall(r"\d+", text.translate(TAMIL_DIGITS)) if len(run) >= MIN_NUMBER_DIGITS}
