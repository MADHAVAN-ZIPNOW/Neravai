"""Language of the question: english, tamil, mixed or unknown, counted in words, not letters.

Mixed means meaningful Tamil AND English content: at least one word of each and the smaller script holding at least a quarter of the words.
A Tamil question that only quotes a case number ("WP 1234/2024 ...") stays Tamil. No letters at all (empty, digits only) is unknown.
The language never changes who may see what: access control does not read it.
"""
import re

from app.rag.query.models import QueryLanguage

TAMIL_WORD = re.compile(r"[஀-௿]+")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
MIXED_MIN_SHARE = 0.25


def detect_query_language(text: str) -> QueryLanguage:
    tamil = len(TAMIL_WORD.findall(text or ""))
    latin = len(LATIN_WORD.findall(text or ""))
    if tamil + latin == 0:
        return "unknown"
    if tamil and latin and min(tamil, latin) / (tamil + latin) >= MIXED_MIN_SHARE:
        return "mixed"
    return "tamil" if tamil > latin else "english"
