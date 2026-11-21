"""Content words of a question and a tolerant word match, for English and Tamil (an agglutinative language: மனு, மனுவை, மனுவில் are one word).

Deterministic and small on purpose: these rules decide relevance and nothing else. Untuned until the golden questions exist.
"""
import re
import unicodedata
from typing import Iterable, List, Set

TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
WORD = re.compile(r"[\w஀-௿]+")
ENGLISH_STOP = set("""a an the of to in on at for by with from as is are was were be been being am do does did done have has had having
and or but if then than that this these those it its it's they them their there here what which who whom whose when where why how
can could should would will shall may might must not no yes any all some each every about into over under after before between
me my mine we our us you your he him his she her please kindly tell show give find list get let know want need like also only just
any more most such same other another whether so very much many said say says one""".split())
TAMIL_STOP = {"என்ன", "எந்த", "யார்", "யாருடைய", "எப்போது", "எப்படி", "ஏன்", "எவ்வளவு", "இந்த", "அந்த", "ஒரு", "மற்றும்", "உள்ள",
              "என்று", "பற்றி", "இது", "அது", "இல்", "ஆகும்", "உள்ளது", "உள்ளன", "இருந்தது", "செய்த", "செய்தார்", "கூறப்பட்டுள்ளது",
              "என்ன?", "தயவுசெய்து", "சொல்லுங்கள்", "காட்டு", "காட்டுங்கள்", "எனக்கு", "ல்", "ஆம்", "ஆண்டு"}
STOP = ENGLISH_STOP | TAMIL_STOP


def is_tamil_word(word: str) -> bool:
    return any("஀" <= ch <= "௿" for ch in word)


def words(text: str) -> List[str]:
    text = unicodedata.normalize("NFC", text).translate(TAMIL_DIGITS).casefold()
    return WORD.findall(text)


def content_terms(text: str) -> List[str]:
    """Words that carry meaning: no stop words, no lone digits, no one- or two-letter Latin words. Order kept, duplicates removed."""
    seen: List[str] = []
    for word in words(text):
        if word in STOP or word.isdigit() or (not is_tamil_word(word) and len(word) < 3):
            continue
        if word not in seen:
            seen.append(word)
    return seen


def term_matches(term: str, vocabulary: Set[str]) -> bool:
    """True if the term, or a form of it, is in the vocabulary: Latin words match on their first four letters (hearing, heard; petition,
    petitioner), Tamil words when one is the start of the other and the shorter has at least three letters (மனு, மனுவை)."""
    if term in vocabulary:
        return True
    tamil = is_tamil_word(term)
    for word in vocabulary:
        if tamil != is_tamil_word(word):
            continue
        if tamil:
            shorter, longer = sorted((term, word), key=len)
            if len(shorter) >= 3 and longer.startswith(shorter):
                return True
        elif len(term) >= 4 and len(word) >= 4 and term[:4] == word[:4]:
            return True
    return False


def coverage(terms: Iterable[str], text: str) -> float:
    """Share of the terms found in the text (1.0 when there are no terms to find)."""
    terms = list(terms)
    if not terms:
        return 1.0
    vocabulary = set(words(text))
    return sum(term_matches(term, vocabulary) for term in terms) / len(terms)
