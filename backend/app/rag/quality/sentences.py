"""Sentence splitting for legal text that never breaks inside an identifier: not after initials ("W.P.", "O.S.", "H.M.O.P."), not after
the abbreviations of case numbers, amounts and titles ("No.", "Rs.", "Sec.", "Thiru.", "Hon'ble"), and not inside a date ("12.03.2023").
A break is a full stop, question mark, exclamation mark or Devanagari danda followed by space and a capital letter, a Tamil letter, a quote or a
bracket, or a line break."""
import re
from typing import List

CANDIDATE = re.compile(r"(?<=[.!?।])\s+(?=[A-Z஀-௿\"(])|\n+")
INITIALS = re.compile(r"(?:\b[A-Za-z]{1,3}\.){2,5}$|\b[A-Z]\.$")  # W.P.  O.S.  H.M.O.P.  Crl.O.P.  and a lone capital (S. 13)
ABBREVIATION = re.compile(r"\b(?:no|nos|rs|mr|mrs|ms|dr|smt|thiru|tmt|selvi|sec|secs|art|sl|vol|ex|vs|v|st|crl|cr|hon'ble|honble|dt|dtd|"
                          r"viz|etc|i\.e|e\.g|para|paras|r/w|u/s)\.$", re.I)


def split_sentences(text: str) -> List[str]:
    parts: List[str] = []
    start = 0
    for match in CANDIDATE.finditer(text):
        before = text[start:match.start()]
        tail = before.rstrip()[-24:]
        if match.group(0).strip(" \t") == "" and "\n" not in match.group(0) and (ABBREVIATION.search(tail) or INITIALS.search(tail.split()[-1] if tail.split() else "")):
            continue  # an abbreviation, not the end of a sentence
        parts.append(before.strip())
        start = match.end()
    parts.append(text[start:].strip())
    return [p for p in parts if p]
