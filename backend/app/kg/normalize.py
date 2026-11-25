"""Name normalisation for entity resolution. Deterministic and conservative.

`normalize_name` gives the comparison form (case, spacing, punctuation, "Sec."/"u/s" and a trailing year for statutes). `ALIASES` is a small,
reviewable seed table (English abbreviations and a few well-known Tamil titles) mapping to one English canonical form, which is the ONLY
route by which a Tamil and an English name are merged. Nothing here guesses a translation: a name that is not in the table keeps its own form.
"""
import re
import unicodedata
from typing import Dict, Optional, Tuple

SPACE = re.compile(r"\s+")
ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")   # invisible joiners/spaces that scanned or typed Tamil often carries: never part of a name
DOTS = re.compile(r"(?<=\w)\.(?=\w|\s|$)")
SECTION_WORDS = re.compile(r"^(?:section|sec|s|u/s|us)\b\.?\s*")
TRAILING_YEAR = re.compile(r"\s*,?\s*(?:of\s+)?(?:19|20)\d{2}$")
LEADING_THE = re.compile(r"^the\s+")

# (label, normalized alias) -> canonical normalized form. A seed for review; extend deliberately, never automatically.
ALIASES: Dict[Tuple[str, str], str] = {
    ("Statute", "hma"): "hindu marriage act",
    ("Statute", "ipc"): "indian penal code",
    ("Statute", "crpc"): "code of criminal procedure",
    ("Statute", "cpc"): "code of civil procedure",
    ("Statute", "bns"): "bharatiya nyaya sanhita",
    ("Statute", "bnss"): "bharatiya nagarik suraksha sanhita",
    ("Statute", "இந்து திருமணச் சட்டம்"): "hindu marriage act",
    ("Statute", "இந்திய தண்டனைச் சட்டம்"): "indian penal code",
    ("Statute", "குற்றவியல் நடைமுறைச் சட்டம்"): "code of criminal procedure",
    ("Statute", "உரிமையியல் நடைமுறைச் சட்டம்"): "code of civil procedure",
}
CANONICAL_TITLES: Dict[str, str] = {
    "hindu marriage act": "Hindu Marriage Act", "indian penal code": "Indian Penal Code", "code of criminal procedure": "Code of Criminal Procedure",
    "code of civil procedure": "Code of Civil Procedure", "bharatiya nyaya sanhita": "Bharatiya Nyaya Sanhita",
    "bharatiya nagarik suraksha sanhita": "Bharatiya Nagarik Suraksha Sanhita",
}
HIGH_RISK_LABELS = ("Case", "Section", "Statute", "Court", "Jurisdiction", "Amendment")   # never merged on similarity alone
FUZZY_MERGE_LABELS = ("LegalConcept", "Topic", "Definition")                              # merged only above a high similarity, same script
FUZZY_MERGE_RATIO = 0.95
FUZZY_FLAG_RATIO = 0.88


def normalize_name(name: str, label: Optional[str] = None) -> str:
    """The comparison form of a name: NFKC, lower case, no stray punctuation or spacing; statutes lose a trailing year and a leading 'the'."""
    text = ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", name)).strip().lower()
    text = DOTS.sub("", text)
    text = SPACE.sub(" ", text).strip(" ,;:-–—")
    if label == "Section":
        text = SECTION_WORDS.sub("section ", text).strip()
    if label == "Statute":
        text = LEADING_THE.sub("", TRAILING_YEAR.sub("", text)).strip()
    return text


def canonical_key(label: str, name: str) -> str:
    """The key two names must share to be the same entity: the normalized form, or its alias target."""
    normalized = normalize_name(name, label)
    return ALIASES.get((label, normalized), normalized)


def display_name(label: str, key: str, first_surface: str) -> str:
    """The readable canonical name: the English title for an alias target, otherwise the first surface form as written (cleaned)."""
    if label == "Statute" and key in CANONICAL_TITLES:
        return CANONICAL_TITLES[key]
    return SPACE.sub(" ", unicodedata.normalize("NFKC", first_surface)).strip()


def digits_of(text: str) -> str:
    """All digits of a name. Names whose numbers differ (Section 13 vs 138, WP 12 vs 21) are never merged by similarity."""
    return "".join(ch for ch in text if ch.isdigit())
