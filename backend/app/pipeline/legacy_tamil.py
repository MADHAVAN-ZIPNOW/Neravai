"""Turn old-style Tamil font text (Bamini, TSCII, ... typed with an English keyboard) into real Unicode Tamil.

Only words that look like legacy Tamil are converted; English words, names and numbers are left exactly as they
are. Every converter is tried and the one that yields the most plausible Tamil wins, so no font has to be guessed
in advance. One document uses one font, so the winner is picked from all of its pages together.
"""
import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from tamil import txt2unicode

from app.pipeline.english_words import ENGLISH_WORDS
from app.pipeline.text_quality import (CONSONANTS, GRANTHA, TextQuality, assess, core_of, is_legacy_candidate,
                                       is_tamil, tamil_token_is_valid)

CONVERTER_NAMES = (
    "bamini", "tscii", "tab", "tam", "vanavil", "shreelipi", "indoweb", "anu", "mylai", "boomi", "indica", "libi",
    "softview", "kavipriya", "dinakaran", "dinamani", "dinathanthy", "murasoli", "nakkeeran", "oldvikatan",
    "pallavar", "koeln",
)
MAX_BRIDGE_LETTERS = 5  # a short unknown word between two legacy words is almost certainly legacy too
LEGACY_LINE_SHARE = 0.35  # in a line this legacy, every unknown Latin word is legacy too
MIN_TAMIL_SHARE = 0.6
MIN_VALID_WORDS = 0.9
MAX_GRANTHA_SHARE = 0.12
MAX_STRAY_SHARE = 0.10
MIN_SCORE_GAIN = 0.15

Run = Tuple[int, int]  # token index range [start, end)


@dataclass
class Conversion:
    text: str
    encoding: str
    words_converted: int
    before: TextQuality
    after: TextQuality


def converters() -> Dict[str, Callable[[str], str]]:
    found = {}
    for name in CONVERTER_NAMES:
        function = getattr(txt2unicode, f"{name}2unicode", None)
        if function:
            found[name] = function
    return found


def has_latin_letter(token: str) -> bool:
    return bool(re.search(r"[A-Za-z]", token)) and not any(is_tamil(c) for c in token)


def is_acronym(core: str) -> bool:
    return len(core) >= 2 and core.isupper() and core.isascii()


def is_english_name(token: str) -> bool:
    """A capitalised word of 5+ letters with no old-font ';' ending: an English name such as Chidambaram."""
    return bool(re.fullmatch(r"[A-Z][a-z]{4,}", core_of(token))) and ";" not in token


def group_lines(tokens: List[str], words: List[int]) -> List[List[int]]:
    lines: List[List[int]] = []
    for i in words:
        if lines and "\n" not in "".join(tokens[lines[-1][-1] + 1:i]):
            lines[-1].append(i)
        else:
            lines.append([i])
    return lines


def is_bridgeable(word: str) -> bool:
    core = core_of(word)
    return 0 < len(core) <= MAX_BRIDGE_LETTERS and core.isalpha() and core.lower() not in ENGLISH_WORDS


def mark_legacy_words(tokens: List[str], words: List[int]) -> Dict[int, bool]:
    """Which word positions look like legacy Tamil."""
    legacy = {i: is_legacy_candidate(tokens[i]) for i in words}
    for line in group_lines(tokens, words):
        latin = [i for i in line if has_latin_letter(tokens[i])]
        strong = [i for i in latin if legacy[i]]
        if len(strong) >= 2 and len(strong) / len(latin) >= LEGACY_LINE_SHARE:
            short_english = []
            for i in latin:
                core = core_of(tokens[i])
                known = core.lower() in ENGLISH_WORDS
                if known and len(core) < 4:
                    short_english.append(i)  # "if" can be old-font Tamil, "at" can be English: decide by neighbours
                elif not (known or is_acronym(core) or is_english_name(tokens[i])):
                    legacy[i] = True
            for i in short_english:
                slot = line.index(i)
                neighbours = line[max(slot - 1, 0):slot] + line[slot + 1:slot + 2]
                legacy[i] = any(legacy[n] for n in neighbours)
    for slot in range(1, len(words) - 1):
        before, here, after = words[slot - 1], words[slot], words[slot + 1]
        if not legacy[here] and legacy[before] and legacy[after] and is_bridgeable(tokens[here]):
            legacy[here] = True
    spread_semicolon_words(tokens, words, legacy)
    return legacy


def spread_semicolon_words(tokens: List[str], words: List[int], legacy: Dict[int, bool]) -> None:
    """A word with an old-font ';' next to a legacy word is legacy too (e.g. a name like "jzpfhryk;")."""
    def joins(i: int) -> bool:
        core = core_of(tokens[i])
        return ";" in tokens[i] and has_latin_letter(tokens[i]) and core.lower() not in ENGLISH_WORDS
    for order in (words, list(reversed(words))):  # spread both ways, so a run of such words is caught
        for slot in range(1, len(order)):
            here, beside = order[slot], order[slot - 1]
            same_line = "\n" not in "".join(tokens[min(here, beside) + 1:max(here, beside)])
            if same_line and not legacy[here] and legacy[beside] and joins(here):
                legacy[here] = True


def find_runs(tokens: List[str]) -> List[Run]:
    """Index ranges of consecutive legacy-looking words on one line (the spaces between them belong to the run)."""
    words = [i for i, token in enumerate(tokens) if not token.isspace()]
    legacy = mark_legacy_words(tokens, words)
    runs: List[Run] = []
    start: Optional[int] = None
    last: Optional[int] = None
    for i in words:
        line_break = last is not None and "\n" in "".join(tokens[last + 1:i])
        if start is not None and last is not None and (line_break or not legacy[i]):
            runs.append((start, last + 1))
            start = last = None
        if legacy[i]:
            start = i if start is None else start
            last = i
    if start is not None and last is not None:
        runs.append((start, last + 1))
    return runs


def has_stray_symbols(word: str) -> bool:
    """A converted Tamil word that still holds Latin letters or symbols was decoded wrongly."""
    return any(c.isascii() and (c.isalpha() or c in "{}[]\\`^~") or 0x80 <= ord(c) <= 0xFF for c in word)


def plausibility(converted: Sequence[str]) -> Tuple[float, float, float, float]:
    """Over all runs: share of Tamil letters, share of correctly spelled words, share of rare Tamil letters,
    share of Tamil words that still contain stray symbols."""
    joined = " ".join(converted)
    letters = [c for c in joined if not c.isspace()]
    share = sum(1 for c in letters if is_tamil(c)) / len(letters) if letters else 0.0
    words = [w for w in joined.split() if any(is_tamil(c) for c in w)]
    valid = sum(1 for w in words if tamil_token_is_valid(w)) / len(words) if words else 0.0
    stray = sum(1 for w in words if has_stray_symbols(w)) / len(words) if words else 1.0
    consonants = [c for c in joined if ord(c) in CONSONANTS]
    grantha = sum(1 for c in consonants if ord(c) in GRANTHA) / len(consonants) if consonants else 1.0
    return share, valid, grantha, stray


def best_encoding(runs_text: Sequence[str]) -> Optional[str]:
    best, best_score = None, 0.0
    for name, function in converters().items():
        try:
            converted = [function(run) for run in runs_text]
        except Exception:  # a converter that cannot read this text is simply not the right one
            continue
        share, valid, grantha, stray = plausibility(converted)
        if share < MIN_TAMIL_SHARE or valid < MIN_VALID_WORDS or grantha > MAX_GRANTHA_SHARE or stray > MAX_STRAY_SHARE:
            continue
        score = 0.5 * valid + 0.3 * share + 0.2 * (1 - min(1.0, grantha / 0.3)) - 0.5 * stray
        if score > best_score:  # strict ">" keeps the earlier, more common font on a tie
            best, best_score = name, score
    return best


def runs_of(text: str) -> List[str]:
    tokens = re.findall(r"\s+|\S+", text)
    return ["".join(tokens[start:end]) for start, end in find_runs(tokens)]


def choose_document_encoding(page_texts: Sequence[str]) -> Optional[str]:
    """One font per document: every page votes for its own best encoding (weighted by how much legacy text it has)."""
    votes: Counter = Counter()
    for text in page_texts:
        runs = runs_of(text)
        winner = best_encoding(runs) if runs else None
        if winner:
            votes[winner] += sum(len(run) for run in runs)
    return votes.most_common(1)[0][0] if votes else None


def apply_encoding(text: str, encoding: str) -> str:
    """Convert the legacy-looking words of `text` with the named converter; everything else is kept as it is."""
    function = converters().get(encoding)
    tokens = re.findall(r"\s+|\S+", text)
    runs = find_runs(tokens) if function else []
    rebuilt, cursor = [], 0
    for start, end in runs:
        rebuilt.extend(tokens[cursor:start])
        rebuilt.append(function("".join(tokens[start:end])))
        cursor = end
    rebuilt.extend(tokens[cursor:])
    return "".join(rebuilt)


def convert_legacy_tamil(text: str, encoding: Optional[str] = None) -> Optional[Conversion]:
    """The text with legacy-font words converted, or None when nothing convincing could be done."""
    runs = runs_of(text)
    if not runs:
        return None
    encoding = encoding or best_encoding(runs)
    if encoding is None or encoding not in converters():
        return None
    new_text = apply_encoding(text, encoding)
    before, after = assess(text), assess(new_text)
    if after.verdict == "garbled" or after.score < before.score + MIN_SCORE_GAIN:
        return None
    return Conversion(new_text, encoding, sum(len(run.split()) for run in runs), before, after)
