"""Text helpers for duplicate detection. Pure functions."""
import hashlib
import re
import string
import unicodedata
from typing import FrozenSet, List, Optional

# Zero-width space, non-joiner, joiner, word joiner, byte-order mark.
_STRIP = {ord(c): None for c in "​‌‍⁠﻿"}
# Lowercase only plain ASCII letters: Tamil has no case, and other scripts are left exactly as they are.
_ASCII_LOWER = {ord(c): c.lower() for c in string.ascii_uppercase}
_NORMALISE = {**_STRIP, **_ASCII_LOWER}
_PUNCTUATION = {ord(c): " " for c in string.punctuation}
_SPACES = re.compile(r"\s+")


def normalize_text(text: Optional[str]) -> str:
    """Unicode-normalised (NFKC), zero-width characters removed, ASCII lowercased, whitespace collapsed and trimmed."""
    if not text:
        return ""
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", text).translate(_NORMALISE)).strip()


def content_fingerprint(text: Optional[str]) -> Optional[str]:
    """SHA-256 of the normalised text; None for empty text (empty chunks are never treated as duplicates of each other)."""
    normalised = normalize_text(text)
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest() if normalised else None


def words_of(text: str) -> List[str]:
    """Words of the normalised text with ASCII punctuation removed (Tamil letters and vowel signs stay in their words)."""
    return normalize_text(text).translate(_PUNCTUATION).split()


def shingles(text: str, size: int) -> FrozenSet[str]:
    """Overlapping runs of `size` words. A text shorter than that is represented by its words."""
    words = words_of(text)
    if len(words) < size:
        return frozenset(words)
    return frozenset(" ".join(words[i:i + size]) for i in range(len(words) - size + 1))


def jaccard(a: FrozenSet[str], b: FrozenSet[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def containment(part: FrozenSet[str], whole: FrozenSet[str]) -> float:
    """Share of `part` that is found in `whole` (1.0 = nothing in `part` is missing from `whole`)."""
    return len(part & whole) / len(part) if part else 0.0


def numbers_of(text: str) -> List[str]:
    """Every run of digits (dates, amounts, survey and case numbers), sorted: two texts with different numbers differ legally."""
    return sorted(re.findall(r"\d+", normalize_text(text)))
