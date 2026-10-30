import math
import re
import unicodedata
from collections import Counter
from typing import Iterable

KEEP_FORMAT_CHARS = {"‌", "‍"}  # joiners are meaningful in Indic scripts
PAGE_NUMBER_RE = re.compile(
    r"^\s*[-–—\[(]?\s*(?:page|pg\.?|பக்கம்)?\s*\d{1,4}\s*(?:of|/)?\s*\d{0,4}\s*[-–—\])]?\s*$", re.I
)
PRINTER_MARK_RE = re.compile(r"^\s*(scanned (with|by) .*|camscanner|\+{1,}|[-_=~*.]{3,})\s*$", re.I)
NUMBERED_RE = re.compile(r"^\s*(\(?\d{1,3}[\.\)]|\([a-z]\)|\([ivx]+\)|[ivx]+\.|[•●▪\-–]\s)", re.I)
TERMINATORS = (".", "?", "!", ":", ";", "।", '"', "”", ")")


def clean_unicode(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace(" ", " ")
    kept = []
    for char in text:
        category = unicodedata.category(char)
        if char in "\n\t" or char in KEEP_FORMAT_CHARS:
            kept.append(char)
        elif category in ("Cc", "Cs", "Co", "Cn") or char in ("�", "​", "﻿"):
            continue
        elif category == "Cf":
            continue
        else:
            kept.append(char)
    return re.sub(r"[ \t]+", " ", "".join(kept))


def fix_hyphenation(text: str) -> str:
    return re.sub(r"(?<=[A-Za-z])-\n\s*(?=[a-z])", "", text)


def normalize_line_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def find_repeated_lines(pages_text: list, edge_lines: int = 3) -> set:
    """Lines that repeat at the top/bottom of many pages are headers/footers."""
    if len(pages_text) < 3:
        return set()
    counts: Counter = Counter()
    for text in pages_text:
        lines = [l for l in text.split("\n") if l.strip()]
        window = max(1, min(edge_lines, len(lines) // 3))  # middle of a page is never an edge
        edges = {normalize_line_key(l) for l in lines[:window] + lines[-window:]}
        counts.update(key for key in edges if len(key) > 3)
    threshold = max(3, math.ceil(0.4 * len(pages_text)))
    return {key for key, count in counts.items() if count >= threshold}


def drop_noise_lines(lines: Iterable, repeated: set) -> list:
    kept = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            kept.append("")
            continue
        if normalize_line_key(stripped) in repeated:
            continue
        if PAGE_NUMBER_RE.match(stripped) or PRINTER_MARK_RE.match(stripped):
            continue
        alnum = sum(c.isalnum() for c in stripped)
        if len(stripped) <= 6 and alnum / len(stripped) < 0.3:  # OCR specks like "|||" or "~."
            continue
        kept.append(stripped)
    return kept


def is_new_paragraph(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    shouting = len(line) <= 90 and len(letters) >= 4 and all(c.isupper() for c in letters if c.isascii())
    return bool(NUMBERED_RE.match(line)) or shouting


def repair_paragraphs(lines: list) -> str:
    """Join hard-wrapped lines into paragraphs; blank lines and numbering start new ones."""
    widths = [len(l) for l in lines if l]
    longest = max(widths) if widths else 0
    paragraphs, current = [], ""
    previous = ""
    for line in lines:
        if not line:
            if current:
                paragraphs.append(current)
            current, previous = "", ""
            continue
        starts_new = bool(current) and (
            is_new_paragraph(line)
            or (previous.endswith(TERMINATORS) and len(previous) < 0.7 * longest)
        )
        if starts_new:
            paragraphs.append(current)
            current = line
        else:
            current = f"{current} {line}" if current else line
        previous = line
    if current:
        paragraphs.append(current)
    return "\n\n".join(paragraphs)


def clean_page_text(text: str, repeated: set) -> str:
    text = fix_hyphenation(clean_unicode(text))
    lines = drop_noise_lines(text.split("\n"), repeated)
    return repair_paragraphs(lines).strip()
