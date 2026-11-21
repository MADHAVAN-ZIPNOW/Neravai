"""Deterministic query rewriting: the same question always gives the same rewrite. It only cleans the wording for search:

- Unicode tidy-up (NFC, zero-width characters), Tamil digits to ASCII digits (the documents mostly use ASCII digits);
- a Latin word glued to a Tamil suffix is split ("Act-ல்" -> "Act ல்") so full-text search can match the English word;
- conversational filler at the start or end ("please", "can you tell me", "தயவுசெய்து") is removed;
- a fixed list of obvious abbreviations is expanded, never when it is part of a case number ("WP 1234/2024" stays);
- a fixed list of obvious misspellings of legal words is corrected.
It never translates and never adds a word that is not an expansion or correction from these lists. The rewrite is an EXTRA search query:
the original question is always searched as well and is the question the answer is written for.
"""
import re
import unicodedata
from typing import Optional

from app.rag.query.safety import is_same_query, query_problem
from app.rag.query.terms import TAMIL_DIGITS
from app.rag.query.vocabulary import expand

ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"))
GLUED = re.compile(r"([A-Za-z0-9])[-‐‑]([஀-௿])")
FILLER_START = re.compile(r"^\s*(?:please|kindly|pls|plz|hi|hello|"
                          r"(?:can|could|would) you(?: please)? (?:tell|show|let) me|i (?:want|would like|need) to know|tell me|"
                          r"do you know|தயவுசெய்து|தயவு செய்து)(?![\w஀-௿])[\s,:-]*", re.I)  # \b fails after Tamil vowel signs
FILLER_END = re.compile(r"[\s,]*(?:please|pls|thanks|thank you|சொல்லுங்கள்|கூறுங்கள்)\s*([?.!]*)\s*$", re.I)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(ZERO_WIDTH).translate(TAMIL_DIGITS)
    text = GLUED.sub(r"\1 \2", text)
    return " ".join(text.split())


def rule_rewrite(question: str) -> str:
    text = normalize_text(question)
    for _ in range(3):  # "please tell me ..." is two fillers in a row
        text = FILLER_END.sub(r"\1", FILLER_START.sub("", text)).strip()
    return " ".join(expand(text).split())


def safe_rule_rewrite(question: str) -> Optional[str]:
    """The rewrite, or None when it would be the same as the question or does not pass the safety check (then the original is used)."""
    rewrite = rule_rewrite(question)
    if not rewrite or is_same_query(question, rewrite) or query_problem(question, rewrite, preserve=True):
        return None
    return rewrite
