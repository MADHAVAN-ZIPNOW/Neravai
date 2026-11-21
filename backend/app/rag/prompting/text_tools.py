"""Small text helpers for prompt assembly: question language and neutralising document text before it goes into a prompt."""
import re
from typing import Literal

Language = Literal["tamil", "english", "mixed"]
TAMIL_FIRST, TAMIL_LAST = 0x0B80, 0x0BFF
TAMIL_SHARE_TAMIL, TAMIL_SHARE_ENGLISH = 0.65, 0.15  # share of Tamil letters among Tamil + Latin letters
ZERO_WIDTH = dict.fromkeys(map(ord, "​⁠﻿‪‫‬‭‮⁦⁧⁨⁩"))
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
FRAME_LINE = re.compile(r"(?m)^[ \t]*(={3,})")  # the source frame is "=== SOURCE ...": a document line cannot start one


def detect_language(text: str) -> Language:
    """Tamil, English or mixed, from the share of Tamil-script letters among all Tamil and Latin letters."""
    tamil = sum(TAMIL_FIRST <= ord(ch) <= TAMIL_LAST for ch in text)
    latin = sum(ch.isascii() and ch.isalpha() for ch in text)
    if tamil + latin == 0:
        return "english"
    share = tamil / (tamil + latin)
    if share >= TAMIL_SHARE_TAMIL:
        return "tamil"
    return "english" if share <= TAMIL_SHARE_ENGLISH else "mixed"


def neutralize(text: str) -> str:
    """Make document or question text safe to place between prompt markers: it can no longer imitate a marker or a source frame.
    Only the characters that form markers change (<<< >>> and lines that start with ===), the words are untouched."""
    cleaned = CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).translate(ZERO_WIDTH)
    cleaned = cleaned.replace("<<<", "‹‹‹").replace(">>>", "›››")
    return FRAME_LINE.sub(lambda m: "—" * len(m.group(1)), cleaned)


def one_line(text: str, limit: int = 80) -> str:
    """A header value (section title and so on) on a single line, neutralised and capped."""
    return " ".join(neutralize(text).split())[:limit]
