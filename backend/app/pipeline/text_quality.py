"""Is this text readable? Judged separately for Tamil and English, because these documents mix both.

Tamil is checked by spelling rules (a vowel sign can only follow a consonant) and by tell-tale corruption
(Tamil letters mixed with Latin-1 symbols, control characters). English is checked by real-word coverage and by
legacy-font markers (punctuation inside words, such as "tpw;fpiuag;").
"""
import re
from dataclasses import dataclass, field
from typing import List

from app.pipeline.english_words import ENGLISH_WORDS

CONSONANTS = range(0x0B95, 0x0BBA)
INDEPENDENT_VOWELS = range(0x0B85, 0x0B95)
VOWEL_SIGNS = tuple(range(0x0BBE, 0x0BC9)) + (0x0BCA, 0x0BCB, 0x0BCC, 0x0BD7)
VIRAMA = 0x0BCD
GRANTHA = {0x0B9C, 0x0BB7, 0x0BB8, 0x0BB9}  # ஜ ஷ ஸ ஹ: rare in real Tamil, common in wrongly decoded text
JOINERS = {0x200C, 0x200D}
SPLIT_VOWEL_PAIRS = {(0x0BC6, 0x0BBE), (0x0BC7, 0x0BBE), (0x0BC6, 0x0BD7)}  # sign pairs that spell ொ ோ ௌ

EDGE_PUNCTUATION = "|\"'“”‘’()[]{}<>.,:;!?-–—/\\"
LEGACY_INSIDE_RE = re.compile(r"[A-Za-z][;\[\]`\\|{}~^][A-Za-z]")
INNER_CAPITAL_RE = re.compile(r"[a-z][A-Z]")
ENGLISH_SHAPE_RE = re.compile(r"^(?:[a-z]+|[A-Z][a-z]+|[A-Z]+)$")

MIN_TOKENS_TO_JUDGE = 3
# Put in the text where a character could not be decoded. Visible on purpose: the cleaning step deletes invisible
# control characters, which would silently drop a letter from a word.
UNDECODED_MARK = "□"


def is_tamil(char: str) -> bool:
    return 0x0B80 <= ord(char) <= 0x0BFF


def is_corrupt_char(char: str) -> bool:
    code = ord(char)
    return 0x80 <= code <= 0x9F or 0xE000 <= code <= 0xF8FF or code == 0xFFFD


def is_latin1_symbol(char: str) -> bool:
    return 0xA1 <= ord(char) <= 0xFF


def tamil_token_is_valid(token: str) -> bool:
    """Spelling rule: vowel signs and the virama only ever follow a consonant (or a split-vowel partner)."""
    previous = 0
    for char in token:
        code = ord(char)
        if code in JOINERS or not is_tamil(char):
            previous = 0 if code not in JOINERS else previous
            continue
        if code == VIRAMA or code in VOWEL_SIGNS:
            after_consonant = previous in CONSONANTS
            after_split_partner = (previous, code) in SPLIT_VOWEL_PAIRS
            if not (after_consonant or after_split_partner):
                return False
        previous = code
    return True


def core_of(token: str) -> str:
    return token.strip(EDGE_PUNCTUATION)


def is_english_shaped(core: str) -> bool:
    if not core or not ENGLISH_SHAPE_RE.match(core):
        return False
    return len(core) <= 3 or bool(re.search(r"[aeiouyAEIOUY]", core))


def is_legacy_marker(token: str) -> bool:
    """A Latin token that looks like old-font Tamil typed on an English keyboard (punctuation or capitals inside)."""
    core = token.strip("|\"'“”‘’()")
    return bool(LEGACY_INSIDE_RE.search(core) or INNER_CAPITAL_RE.search(core))


def is_legacy_candidate(token: str) -> bool:
    """Should this token be tried through a legacy-font converter? English words and names are left alone."""
    core = core_of(token)
    if not re.search(r"[A-Za-z]", token) or any(is_tamil(c) for c in token):
        return False
    if is_legacy_marker(token):
        return True
    if core.lower() in ENGLISH_WORDS:
        return False
    return not is_english_shaped(core)


@dataclass
class TextQuality:
    score: float = 1.0
    verdict: str = "ok"  # ok | suspect | garbled
    reasons: List[str] = field(default_factory=list)
    tamil_tokens: int = 0
    latin_tokens: int = 0
    mixed_tokens: int = 0  # words that mix Tamil letters with stray symbols: the mark of a symbol-font PDF

    def as_dict(self) -> dict:
        return {"score": round(self.score, 3), "verdict": self.verdict, "reasons": self.reasons,
                "tamil_tokens": self.tamil_tokens, "latin_tokens": self.latin_tokens}


def ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def assess(text: str) -> TextQuality:
    tokens = [t for t in (raw.strip("|") for raw in text.split()) if t]
    visible = [c for c in text if not c.isspace() and c != "|"]
    quality = TextQuality()
    if len(tokens) < MIN_TOKENS_TO_JUDGE and not any(is_corrupt_char(c) for c in visible):
        quality.reasons.append("too short to judge")
    corrupt = sum(1 for c in visible if is_corrupt_char(c)) + 5 * text.count("(cid:")
    symbols = sum(1 for c in visible if is_latin1_symbol(c))
    tamil_only = [t for t in tokens if any(is_tamil(c) for c in t) and not any(c.isascii() and c.isalpha() or is_latin1_symbol(c) or c in "{}[]\\" for c in t)]
    mixed = [t for t in tokens if any(is_tamil(c) for c in t) and t not in tamil_only
             and any(c.isascii() and c.isalpha() or is_latin1_symbol(c) or c in "{}[]\\" for c in t)]
    latin = [t for t in tokens if re.search(r"[A-Za-z]", t) and not any(is_tamil(c) for c in t)]
    markers = [t for t in latin if is_legacy_marker(t)]
    known_pool = [core_of(t).lower() for t in latin if len(core_of(t)) >= 3 and core_of(t).isalpha()]
    known_ratio = ratio(sum(1 for w in known_pool if w in ENGLISH_WORDS), len(known_pool))
    valid_ratio = ratio(sum(1 for t in tamil_only if tamil_token_is_valid(t)), len(tamil_only))
    consonants = [c for t in tamil_only for c in t if ord(c) in CONSONANTS]
    grantha_ratio = ratio(sum(1 for c in consonants if ord(c) in GRANTHA), len(consonants))
    corrupt_ratio = ratio(corrupt, len(visible))
    symbol_ratio = ratio(symbols, len(visible))
    mixed_ratio = ratio(len(mixed), len(mixed) + len(tamil_only))
    marker_ratio = ratio(len(markers), len(latin))
    quality.tamil_tokens, quality.latin_tokens = len(tamil_only) + len(mixed), len(latin)
    quality.mixed_tokens = len(mixed)

    garbled = []
    if corrupt_ratio > 0.005:
        garbled.append(f"control or private-use characters ({corrupt} found)")
    if len(mixed) >= 3 and mixed_ratio > 0.15:
        garbled.append(f"{len(mixed)} words mix Tamil letters with Latin symbols")
    if len(tamil_only) >= 6 and valid_ratio < 0.75:
        garbled.append(f"only {valid_ratio:.0%} of Tamil words follow Tamil spelling rules")
    if len(markers) >= 2 and marker_ratio >= 0.4:
        garbled.append(f"{len(markers)} words look like old-font Tamil typed in English letters")
    suspect = []
    if UNDECODED_MARK in text:
        suspect.append(f"{text.count(UNDECODED_MARK)} character(s) could not be decoded")
    if symbol_ratio > 0.01:
        suspect.append(f"{symbols} Latin-1 symbol characters")
    if grantha_ratio > 0.2 and len(consonants) >= 20:
        suspect.append("too many rare Tamil letters (wrong decoding?)")
    if len(known_pool) >= 15 and known_ratio < 0.10:
        suspect.append(f"few recognisable English words ({known_ratio:.0%})")

    penalty = (min(2.0 * corrupt_ratio, 0.6) + 0.8 * mixed_ratio + 0.7 * marker_ratio
               + (0.6 * (1 - valid_ratio) if len(tamil_only) >= 3 else 0.0)
               + min(symbol_ratio * 5, 0.3) + (0.2 if suspect and not garbled else 0.0))
    quality.score = max(0.0, min(1.0, 1.0 - penalty))
    quality.reasons = garbled + suspect if (garbled or suspect) else quality.reasons
    quality.verdict = "garbled" if garbled else ("suspect" if suspect else "ok")
    return quality
