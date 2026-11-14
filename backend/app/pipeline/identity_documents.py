"""Pages that are really an identity card (PAN, Aadhaar, licence, voter ID, passport) must not become searchable.

A card scan is short; a petition that merely quotes an Aadhaar number is long. So a page only counts as a card
when it is short AND carries card wording.
"""
import re

MAX_CARD_WORDS = 90
STRONG_PHRASES = (
    "permanent account number", "unique identification authority", "aadhaar", "aadhar", "elector photo identity",
    "election commission of india", "driving licence", "driving license", "passport no", "ration card",
)
WEAK_PHRASES = ("income tax department", "date of birth", "father's name", "signature", "govt. of india", "dob")
MIN_WEAK_PHRASES = 2
ID_REASON = "ID_DOCUMENT: looks like an identity card (PAN, Aadhaar, licence, voter ID or passport)"


def looks_like_identity_card(text: str) -> bool:
    words = text.split()
    if not words or len(words) > MAX_CARD_WORDS:
        return False
    lowered = re.sub(r"\s+", " ", text.lower())
    if any(phrase in lowered for phrase in STRONG_PHRASES):
        return True
    return sum(1 for phrase in WEAK_PHRASES if phrase in lowered) >= MIN_WEAK_PHRASES
