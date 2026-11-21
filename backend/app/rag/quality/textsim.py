"""Text similarity for near-duplicate detection: overlap of word 3-grams after normalising case, spacing and punctuation. Works the same for
Tamil and English (it compares words, not letters). A scanned copy with different spacing or punctuation scores close to 1."""
import re
from typing import FrozenSet

from app.rag.query.terms import words

SHINGLE = 3


def shingles(text: str) -> FrozenSet[str]:
    tokens = words(re.sub(r"[^\w஀-௿\s]", " ", text))
    if len(tokens) < SHINGLE:
        return frozenset([" ".join(tokens)]) if tokens else frozenset()
    return frozenset(" ".join(tokens[i:i + SHINGLE]) for i in range(len(tokens) - SHINGLE + 1))


def similarity(a: str, b: str) -> float:
    """Jaccard overlap of the two texts' word 3-grams, 0 to 1."""
    left, right = shingles(a), shingles(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)
