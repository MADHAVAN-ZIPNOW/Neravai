"""Conservative context compression, in code (OFF by default: RAG_QUALITY_COMPRESSION_ENABLED). No model is used.

Works on whole sentences and never rewrites one. A sentence is KEPT if any of these holds:
  - it shares a content word or a number with the question;
  - it holds a legal entity: a date, case number, section, statute, amount, court or party role;
  - it is (part of) a conflicting sentence the sufficiency check protected.
Otherwise it is removed when it is boilerplate (verification, salutation, signature lines) or carries no legal entity at all.
Removed stretches become " [...] ", so the model sees the gap and a quote can never join text across it (the A3 check also verifies every quote
against the original chunk). Tables are never compressed. A chunk with fewer than RAG_QUALITY_COMPRESSION_MIN_SENTENCES sentences, a chunk
where nothing or everything would be removed, and any failure all return the original text unchanged.
"""
import re
from dataclasses import dataclass
from typing import Iterable, List

from app.pipeline.case_metadata import DATE_DAY_MONTH, DATE_NUMERIC
from app.rag.quality.sentences import split_sentences
from app.rag.query.entities import CASE_NUMBER, SECTION, STATUTE
from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import normalize, number_runs

GAP = " [...] "
AMOUNT = re.compile(r"(?:rs\.?|₹|inr|ரூ\.?)\s*[\d,]+", re.I)
PARTY = re.compile(r"\b(petitioners?|respondents?|plaintiffs?|defendants?|appellants?|accused|complainants?)\b|மனுதாரர்|எதிர்மனுதாரர்", re.I)
COURT = re.compile(r"\b(court|tribunal|bench|magistrate|judge)\b|நீதிமன்ற", re.I)
BOILERPLATE = re.compile(r"\b(do hereby verify|true to the best of my knowledge|solemnly affirm|most respectfully sheweth|verified at|"
                         r"identified by|before me|signature of|counsel for the (petitioner|respondent))\b|உண்மை என உறுதி", re.I)


@dataclass(frozen=True)
class Compressed:
    text: str
    removed: int = 0

    @property
    def changed(self) -> bool:
        return self.removed > 0


def sentences(text: str) -> List[str]:
    return split_sentences(text)


def has_legal_entity(sentence: str) -> bool:
    return any(p.search(sentence) for p in (DATE_NUMERIC, DATE_DAY_MONTH, CASE_NUMBER, SECTION, STATUTE, AMOUNT, PARTY, COURT))


def keep(sentence: str, terms: List[str], numbers: set, protected: List[str]) -> bool:
    lowered = normalize(sentence)
    if any(p and (p in lowered or lowered in p) for p in protected):
        return True
    if (terms and coverage(terms, sentence) > 0) or (numbers and numbers & number_runs(sentence)):
        return True
    return has_legal_entity(sentence) and not BOILERPLATE.search(sentence)


def compress(text: str, question: str, protected: Iterable[str] = (), min_sentences: int = 3) -> Compressed:
    try:
        if "|" in text and "\n" in text:
            return Compressed(text)  # a table: never compressed
        parts = sentences(text)
        if len(parts) < min_sentences:
            return Compressed(text)
        guard = [normalize(p) for p in protected if p]
        terms, numbers = content_terms(question), number_runs(question)
        kept = [keep(s, terms, numbers, guard) for s in parts]
        if all(kept) or not any(kept):
            return Compressed(text)  # nothing to remove, or unsure what matters: keep the original
        pieces, gap = [], False
        for sentence, wanted in zip(parts, kept):
            if wanted:
                pieces.append((GAP.strip() + " " if gap else "") + sentence)
                gap = False
            else:
                gap = True
        result = " ".join(pieces) + (GAP.rstrip() if gap else "")
        if any(normalize(s) not in normalize(text) for s, wanted in zip(parts, kept) if wanted):
            return Compressed(text)
        return Compressed(result, removed=kept.count(False))
    except Exception:  # noqa: BLE001 - compression is an optimisation; on any doubt the original goes in
        return Compressed(text)
