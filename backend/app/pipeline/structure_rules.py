import re
from typing import Optional

# Ordered: first match wins. English + Tamil legal vocabulary.
SECTION_PATTERNS = [
    ("ANNEXURE", re.compile(r"^(annexure|annexures|exhibit|schedule)\b[\s\-–:]*[\w\-/\. ]{0,25}$|^இணைப்பு|^ஆவணம்\s*[\w\-/]{0,10}$", re.I)),
    ("AFFIDAVIT", re.compile(r"^(proof\s+)?affidavit\b|^பிரமாண|^உறுதிமொழி", re.I)),
    ("INTERIM_APPLICATION", re.compile(r"^(interim application|i\.?a\.?\s*no|stay application|application for (stay|interim))|^இடைக்கால", re.I)),
    ("PRAYER", re.compile(r"^(prayer|it is therefore prayed|wherefore|relief sought|reliefs?)\b|^வேண்டுகோள்|^பிரார்த்தனை|^கோருவது", re.I)),
    ("GROUNDS", re.compile(r"^(grounds?|grounds of (appeal|revision|petition))\b|^காரணங்கள்", re.I)),
    ("FACTS", re.compile(r"^(facts of the case|brief facts|statement of facts|facts)\b|^உண்மைகள்|^வழக்கின் சுருக்கம்", re.I)),
    ("EVIDENCE", re.compile(r"^(list of )?(evidence|witnesses|documents relied)\b|^சாட்சி", re.I)),
    ("PARTIES", re.compile(r"^(between|parties|cause title)\b|^(மனுதாரர்|எதிர்மனுதாரர்|வாதி|பிரதிவாதி)", re.I)),
    ("INDEX", re.compile(r"^(index|table of contents|list of dates)\b|^பொருளடக்கம்|^அட்டவணை", re.I)),
    ("NOTICE", re.compile(r"^(legal notice|notice|reply notice)\b|^அறிவிப்பு|^நோட்டீஸ்", re.I)),
    ("ORDER", re.compile(r"^(order|judgment|judgement|common order)\b|^உத்தரவு|^தீர்ப்பு", re.I)),
]
NUMBER_PREFIX_RE = re.compile(r"^\s*(?:\(?[ivx\d]{1,4}[\.\)]\s*)")
PARAGRAPH_NUMBER_RE = re.compile(r"^\s*\(?(\d{1,3}|[a-z]|[ivx]{1,4})[\.\)]\s", re.I)
MAX_HEADING_CHARS = 150
MAX_HEADING_WORDS = 12


def looks_like_sentence_fragment(text: str) -> bool:
    """A line cut from the middle of a sentence is not a heading: it starts in lowercase or runs on like prose.

    A sentence that crosses a page break leaves its second half at the top of the next page, for example
    "order passed by this Hon'ble Court if ...". That must not be read as an ORDER heading.
    """
    first_letter = next((c for c in text if c.isalpha()), "")
    return (first_letter.isascii() and first_letter.islower()) or len(text.split()) > MAX_HEADING_WORDS


def heading_kind(text: str) -> Optional[str]:
    """Return the section kind when this block is a heading, else None."""
    stripped = text.strip()
    if not stripped or "\n" in stripped or len(stripped) > MAX_HEADING_CHARS:
        return None
    if looks_like_sentence_fragment(stripped):
        return None
    candidate = NUMBER_PREFIX_RE.sub("", stripped).strip(" :.-–")
    for kind, pattern in SECTION_PATTERNS:
        if pattern.search(candidate):
            return kind
    return None


def is_title_like(text: str) -> bool:
    letters = [c for c in text if c.isalpha() and c.isascii()]
    return len(text) <= 120 and len(letters) >= 6 and all(c.isupper() for c in letters)


def paragraph_number(text: str) -> Optional[str]:
    match = PARAGRAPH_NUMBER_RE.match(text)
    return match.group(1) if match else None
