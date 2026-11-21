"""The code check every generated query must pass: rewrites, translations, extra queries and sub-questions alike. A rejected query is
dropped and the original question is used; a reason code (never the text) is returned for the trace.

A query is rejected if it:
- is empty, too long, or contains prompt markers or JSON;
- contains a number (two or more digits) the question does not contain - a changed date, amount or case number;
- names a case number, court, section, statute or party the question does not name;
- asks for legal advice, or adds a judgment word ("valid", "illegal", "guilty", ...) the question does not use;
- (when `preserve` is set, for rewrites) drops a number, case number, section or statute the question names.
"""
import re
from typing import Optional

from app.rag.query.entities import extract_entities
from app.rag.query.understanding import requests_legal_advice
from app.rag.query.vocabulary import expand
from app.rag.verification.text import number_runs

MARKERS = re.compile(r"<<<|>>>|^\s*===|[{}]|\n", re.M)
CONCLUSIONS = re.compile(r"(\b(?:valid|invalid|illegal|unlawful|lawful|liable|guilty|innocent|win|wins|winning|lose|dismissed|allowed|granted|"
                         r"rejected|quashed|acquitted|convicted|entitled|void|time-barred)\b|சட்டவிரோத|குற்றவாளி|தள்ளுபடி)", re.I)
CHECKED_KINDS = ("case_number", "court", "section", "statute", "party")
PRESERVED_KINDS = ("case_number", "section", "statute")
MAX_CHARS = 300


def entity_values(text: str, kinds) -> set:
    return {(e.kind, e.value.casefold()) for e in extract_entities(text) if e.kind in kinds}


def known_entities(question: str, kinds) -> set:
    """What the question names, also counting its fixed abbreviation expansions ("HC" names the High Court)."""
    return entity_values(question, kinds) | entity_values(expand(question), kinds)


def query_problem(question: str, candidate: str, preserve: bool = False) -> Optional[str]:
    """None if the candidate is safe to search with, else a short reason code."""
    text = (candidate or "").strip()
    if not text:
        return "empty"
    if len(text) > max(MAX_CHARS, 2 * len(question) + 40):
        return "too_long"
    if MARKERS.search(text):
        return "markers"
    if number_runs(text) - number_runs(question):
        return "new_number"
    if entity_values(text, CHECKED_KINDS) - known_entities(question, CHECKED_KINDS):
        return "new_entity"
    if requests_legal_advice(text) and not requests_legal_advice(question):
        return "advice"
    if {m.casefold() for m in CONCLUSIONS.findall(text)} - {m.casefold() for m in CONCLUSIONS.findall(question)}:
        return "conclusion"
    if preserve and (number_runs(question) - number_runs(text) or entity_values(question, PRESERVED_KINDS) - entity_values(text, PRESERVED_KINDS)):
        return "dropped_identifier"
    return None


def is_same_query(question: str, candidate: str) -> bool:
    return " ".join(question.split()).casefold() == " ".join(candidate.split()).casefold()


def accept_queries(question: str, suggestions, preserve: bool, taken) -> tuple:
    """(the suggestions that are safe, new and not already taken, how many were rejected as unsafe)."""
    kept, rejected = [], 0
    for text in suggestions:
        text = " ".join((text or "").split())
        if not text or is_same_query(question, text) or any(is_same_query(t, text) for t in list(taken) + kept if t):
            continue
        if query_problem(question, text, preserve=preserve):
            rejected += 1
            continue
        kept.append(text)
    return kept, rejected
