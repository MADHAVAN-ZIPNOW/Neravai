import re
from typing import Optional

MIN_LETTERS_TO_JUDGE = 40
PUNCT_IN_WORD_RE = re.compile(r"[A-Za-z]{1,}[;\[\]`\\|]+[A-Za-z]*")


def _ratio(count: int, total: int) -> float:
    return count / total if total else 0.0


def check_script_sanity(text: str) -> Optional[str]:
    """Return a review reason when text looks like legacy-font gibberish, else None."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < MIN_LETTERS_TO_JUDGE:
        return None
    junk = sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF or c == "�")
    if _ratio(junk, len(text)) > 0.02:
        return "SCRIPT_SANITY: private-use or replacement characters"
    latin_extended = sum(1 for c in letters if 0x00C0 <= ord(c) <= 0x024F)
    if _ratio(latin_extended, len(letters)) > 0.12:
        return "SCRIPT_SANITY: legacy font mapping (Latin-extended letters)"
    words = text.split()
    if _ratio(len(PUNCT_IN_WORD_RE.findall(text)), len(words)) > 0.10:
        return "SCRIPT_SANITY: legacy Tamil font (punctuation inside words)"
    latin_letters = sum(1 for c in letters if c.isascii())
    if _ratio(latin_letters, len(letters)) > 0.5:
        tokens = re.findall(r"[A-Za-z]{4,}", text)
        vowelless = sum(1 for t in tokens if not re.search(r"[aeiouyAEIOUY]", t))
        if tokens and _ratio(vowelless, len(tokens)) > 0.25:
            return "SCRIPT_SANITY: too many vowel-less words"
    return None
