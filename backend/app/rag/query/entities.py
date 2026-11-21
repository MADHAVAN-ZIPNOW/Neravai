"""Explicit legal entities in the question: case numbers, dates, years, courts, sections, statutes, parties, document types and a requested
document language. Only what is written is found; nothing is guessed. The patterns reuse ingestion's own (case_metadata.py), so a value
found here has the same shape as the value stored on the chunks.

`certain` marks an entity that may become a metadata filter (see filters.py); the others are candidates for relevance checks only.
"""
import re
from typing import List

from app.pipeline.case_metadata import DATE_DAY_MONTH, DATE_MONTH_DAY, DATE_NUMERIC, DOCUMENT_TYPES, MONTHS, PREFIX
from app.rag.query.models import Entity
from app.search.filters import normalise_case_number

CASE_NUMBER = re.compile(rf"\b({PREFIX})\.?\s*(?:\([A-Z]{{2,3}}\)\s*)?(?:Nos?\.?\s*)?(\d{{1,6}})\s*(?:of|/|-)\s*(\d{{4}}|\d{{2}})\b", re.I)
YEAR = re.compile(r"(?<![\d./-])(19[5-9]\d|20[0-3]\d)(?![\d./-])")
YEAR_PHRASE = re.compile(r"\b(?:in|from|during|of|for|since|year)\s+(19[5-9]\d|20[0-3]\d)\b|(19[5-9]\d|20[0-3]\d)\s*(?:ஆம்\s*ஆண்டு|இல்)", re.I)
COURTS = [("Supreme Court", r"supreme court|உச்ச\s*நீதிமன்ற"), ("High Court", r"high court|madras high court|உயர்\s*நீதிமன்ற"),
          ("Family Court", r"family court|குடும்ப\s*நல\s*நீதிமன்ற"), ("District Court", r"district court|மாவட்ட\s*நீதிமன்ற"),
          ("Sessions Court", r"sessions court"), ("Munsif", r"munsif"), ("Judicial Magistrate", r"judicial magistrate")]
SECTION = re.compile(r"(?:\bsection|\bsec\.?|\bu/s\.?|பிரிவு)\s*(\d{1,4}[A-Za-z]?)", re.I)
STATUTE = re.compile(r"\b(IPC|Cr\.?P\.?C|C\.?P\.?C|Indian Penal Code|Code of (?:Civil|Criminal) Procedure|"
                     r"(?:[A-Z][a-z]+\s){1,5}Act(?:,?\s(?:19|20)\d\d)?)\b")
PARTY = re.compile(r"\b(?:petitioner|respondent|plaintiff|defendant|accused|appellant)\s+((?:[A-Z][a-z]+)(?:\s[A-Z][a-z]+)?)")
VERSUS = re.compile(r"\b([A-Z][a-z]+)\s+(?:vs?\.?|versus)\s+([A-Z][a-z]+)\b")
DOC_LANGUAGE = re.compile(r"\b(tamil|english)[\s-]+(?:language\s+)?(?:documents?|petitions?|affidavits?|orders?|judgments?|notices?|files?|deeds?|records?)\b"
                          r"|\bin\s+(tamil|english)\b|(தமிழ்)\s*(?:ஆவண|மனு)", re.I)
PLURAL_DOC = re.compile(r"\b(petitions|affidavits|judgments|judgements|orders|notices|vakalats|plaints|deeds|records|documents)\b|மனுக்கள்|ஆவணங்கள்", re.I)
# In a question these words name a person or are everyday words: "petitioner" is not a petition, "order" alone is not a judgment.
QUESTION_PATTERNS = {"petition": r"petitions?\b(?!er)|மனு(?!தாரர்)", "judgment_order": r"judg(?:e)?ments?|\borders\b|தீர்ப்பு|உத்தரவுகள்"}


def case_numbers(text: str) -> List[Entity]:
    found: List[str] = []
    for match in CASE_NUMBER.finditer(text):
        value = normalise_case_number(match.group(0))
        if value not in found:
            found.append(value)
    return [Entity(kind="case_number", value=v, certain=True) for v in found]


def dates(text: str) -> List[Entity]:
    found = [m.group(0) for m in DATE_NUMERIC.finditer(text)]
    found += [m.group(0) for m in DATE_DAY_MONTH.finditer(text) if m.group(2)[:3].lower() in MONTHS]
    found += [m.group(0) for m in DATE_MONTH_DAY.finditer(text) if m.group(1)[:3].lower() in MONTHS]
    return [Entity(kind="date", value=v) for v in dict.fromkeys(found)]  # a date is a fact to find, never a filter by itself


def years(text: str, no_dates_text: str) -> List[Entity]:
    """A bare year. Certain (filterable) only when written as a period ("in 2023", "from 2023", "2023 ஆம் ஆண்டு")."""
    phrased = {a or b for a, b in YEAR_PHRASE.findall(no_dates_text)}
    return [Entity(kind="year", value=y, certain=y in phrased) for y in dict.fromkeys(YEAR.findall(no_dates_text))]


def courts(text: str) -> List[Entity]:
    lowered = text.lower()
    return [Entity(kind="court", value=name, certain=True) for name, pattern in COURTS if re.search(pattern, lowered)][:1]


def document_types(text: str) -> List[Entity]:
    lowered, plural = text.lower(), bool(PLURAL_DOC.search(text))
    for kind, pattern in DOCUMENT_TYPES:
        pattern = QUESTION_PATTERNS.get(kind, pattern)
        if kind in ("letter", "legal_notice_other", "counter_statement", "memo", "bar_letter"):
            continue  # too generic in a question ("order", "counter", "letter" are everyday words)
        if re.search(pattern, lowered):
            return [Entity(kind="document_type", value=kind, certain=plural)]  # "show me petitions": certain; "the petition says": not
    return []


def extract_entities(text: str) -> List[Entity]:
    cases, found_dates = case_numbers(text), dates(text)
    stripped = DATE_NUMERIC.sub(" ", CASE_NUMBER.sub(" ", text))
    entities = cases + found_dates + years(text, stripped) + courts(text)
    entities += [Entity(kind="section", value=v) for v in dict.fromkeys(SECTION.findall(text))]
    entities += [Entity(kind="statute", value=" ".join(v.split())) for v in dict.fromkeys(STATUTE.findall(text))]
    parties = [m for m in PARTY.findall(text)] + [name for pair in VERSUS.findall(text) for name in pair]
    entities += [Entity(kind="party", value=v) for v in dict.fromkeys(parties)]
    entities += document_types(text)
    language = DOC_LANGUAGE.search(text)
    if language:
        word = next(g for g in language.groups() if g)
        explicit = bool(language.group(1) or language.group(3)) or bool(PLURAL_DOC.search(text))  # "in Tamil" alone may mean the answer language
        entities.append(Entity(kind="language", value="tamil" if word.lower() in ("tamil", "தமிழ்") else "english", certain=explicit))
    return entities
