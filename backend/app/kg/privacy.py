"""Privacy rules for the KG: what is never sent to the model, never extracted and never stored.

- `mask_text` hides identifiers (Aadhaar, PAN, phone, e-mail, IFSC, long digit runs) with a mask character of the SAME LENGTH, so every
  character offset in the masked text is also valid in the original chunk. The model only ever sees the masked text, and evidence quotes
  are cut from the masked text, so an identifier can never reach Neo4j through a quote.
- `has_pii` rejects an extracted name that is, or contains, an identifier.
- Personal names are not detectable by pattern, so the extraction schema simply has no person type: only legal entities are extracted
  (statutes, sections, cases, courts, jurisdictions, amendments, definitions, concepts, topics, dates).
Counts and codes are the only things ever logged; never the text."""
import re
from typing import List, Pattern, Tuple

MASK = "•"   # a bullet: not a letter, so masked text does not change language detection
PATTERNS: List[Tuple[str, Pattern]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("PHONE", re.compile(r"(?<![\d/])(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")),
    ("LONG_NUMBER", re.compile(r"(?<!\d)\d{11,}(?!\d)")),   # account, card and similar numbers; case numbers and years are far shorter
]


def find_pii(text: str) -> List[Tuple[str, int, int]]:
    """(kind, start, end) of every identifier in the text, in order of position, without overlaps."""
    found: List[Tuple[str, int, int]] = []
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(text):
            found.append((kind, match.start(), match.end()))
    found.sort(key=lambda item: (item[1], -item[2]))
    merged: List[Tuple[str, int, int]] = []
    for kind, start, end in found:
        if merged and start < merged[-1][2]:
            continue
        merged.append((kind, start, end))
    return merged


def mask_text(text: str) -> Tuple[str, int]:
    """(masked text of the same length, number of identifiers hidden)."""
    spans = find_pii(text)
    if not spans:
        return text, 0
    out, last = [], 0
    for _kind, start, end in spans:
        out.append(text[last:start])
        out.append(MASK * (end - start))
        last = end
    out.append(text[last:])
    return "".join(out), len(spans)


def has_pii(text: str) -> bool:
    return MASK in text or bool(find_pii(text))
