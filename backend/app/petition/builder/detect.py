"""Finds case-specific facts that have a recognisable shape: dates, amounts, case and FIR numbers, ages, phone
numbers, ID numbers, vehicle numbers. Works on one paragraph at a time and knows English and Tamil forms.
Names and addresses are found in names.py."""
import re
from dataclasses import dataclass

from app.petition.services.template_validation import PHONE_DIGITS, PII_PATTERNS

EN_MONTHS = "Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
TA_MONTHS = "ஜனவரி|பிப்ரவரி|மார்ச்|ஏப்ரல்|மே|ஜூன்|ஜூலை|ஆகஸ்ட்|செப்டம்பர்|அக்டோபர்|நவம்பர்|டிசம்பர்"
COURT_PREFIX = r"(?:HMOP|H\.M\.O\.P|O\.?S|O\.?P|C\.?M\.?P|C\.?C|S\.?C|M\.?C|Crl\.?\s*O\.?P|Crl\.?\s*M\.?P|W\.?P|W\.?A|S\.?L\.?P|A\.?S)"

# (kind, compiled pattern, group that holds the fact or 0). Earlier entries win where two overlap.
PATTERNS: list[tuple[str, "re.Pattern[str]", int]] = [
    ("case_number", re.compile(rf"\b{COURT_PREFIX}\.?\s*(?:No\.?|எண்\.?)?\s*[:.]?\s*(\d{{1,6}})\s*(?:/|of)\s*((?:19|20)?\d{{2}})\b", re.I), 1),
    ("case_year", re.compile(rf"\b{COURT_PREFIX}\.?\s*(?:No\.?|எண்\.?)?\s*[:.]?\s*\d{{1,6}}\s*(?:/|of)\s*((?:19|20)?\d{{2}})\b", re.I), 1),
    ("fir_number", re.compile(r"(?:\bF\.?I\.?R\.?|\bCrime|\bCr\.?|குற்ற)\s*(?:No\.?|Number|எண்\.?)?\s*[:.]?\s*(\d{1,6}\s*/\s*(?:19|20)?\d{2})\b"), 1),
    ("case_number", re.compile(r"\bNo\.?\s*(\d{1,6})\s*(?:/|of)\s*((?:19|20)\d{2})\b"), 1),
    ("case_year", re.compile(r"\bNo\.?\s*\d{1,6}\s*(?:/|of)\s*((?:19|20)\d{2})\b"), 1),
    ("email", PII_PATTERNS["email address"], 0),
    ("aadhaar", re.compile(r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)"), 0),
    ("phone", PHONE_DIGITS, 0),
    ("pan", PII_PATTERNS["PAN"], 0),
    ("enrolment", re.compile(r"\b(?:M\s*[./]?\s*S|M\.?D|TN)\s*[./]\s*\d{1,6}\s*/\s*(?:19|20)\d{2}\b", re.I), 0),  # Ms/12/2010, M/S.905/1999
    ("vehicle", re.compile(r"\b[A-Z]{2}[\s-]?\d{2}[\s-]?[A-Z]{1,3}[\s-]?\d{4}\b"), 0),
    # only the number is the fact: 'Rs.' and '/-' stay in the template as the petition wrote them
    ("amount", re.compile(r"(?:Rs\.?|INR|₹|ரூ\.?|ரூபாய்)\s*(\d[\d,]*(?:\.\d+)?)"), 1),
    ("amount", re.compile(r"(?<![\d/.,-])(\d[\d,]*(?:\.\d+)?)\s*/-"), 1),
    ("amount", re.compile(r"\b(\d[\d,]*)\s*(?:rupees|ரூபாய்)", re.I), 1),
    ("date", re.compile(r"\b\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*(?:19|20)?\d{2}\b"), 0),
    ("date", re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:day\s+of\s+|of\s+)?(?:{EN_MONTHS})\.?,?\s*(?:19|20)\d{{2}}\b", re.I), 0),
    ("date", re.compile(rf"\b(?:{EN_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19|20)\d{{2}}\b", re.I), 0),
    ("date", re.compile(rf"\d{{1,2}}\s*(?:ஆம்\s*தேதி\s*)?(?:{TA_MONTHS})\s*,?\s*(?:19|20)\d{{2}}"), 0),
    # a pincode may end a sentence ("Salem - 636001."), so a full stop after it is fine; digits, '/x' or '.5' after it are not
    ("pincode", re.compile(r"(?<![\d/.,])(?<!\d-)[1-9]\d{2}\s?\d{3}(?!\d|[/.]\d|,\d)"), 0),
    ("age", re.compile(r"\b(?:aged|age)\s*(?:about|around|of)?\s*:?\s*(\d{1,3})\b", re.I), 1),
    ("age", re.compile(r"(?<![\d/.-])(\d{1,3})\s*(?:years|yrs)\s*old\b", re.I), 1),
    ("age", re.compile(r"(\d{1,3})\s*வயது"), 1),
]
LONG_NUMBER = re.compile(PII_PATTERNS["long digit run (bank or ID number)"].pattern)


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    kind: str
    role: str = ""
    confidence: float = 0.9


def _overlaps(found: Found, accepted: list[Found]) -> bool:
    return any(found.start < a.end and a.start < found.end for a in accepted)


def find_structured(text: str) -> list[Found]:
    """Every fact of a recognisable shape in the text, sorted by position, without overlaps."""
    accepted: list[Found] = []
    for kind, pattern, group in PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span(group) if group else match.span()
            if start == end:
                continue
            found = Found(start, end, kind)
            if not _overlaps(found, accepted):
                accepted.append(found)
    for match in LONG_NUMBER.finditer(text):  # any other long digit run: a bank or ID number
        found = Found(match.start(), match.end(), "number", confidence=0.7)
        if not _overlaps(found, accepted):
            accepted.append(found)
    return sorted(accepted, key=lambda f: f.start)
