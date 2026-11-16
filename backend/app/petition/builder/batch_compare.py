"""Compares petitions of the same kind that were uploaded together. What a petition keeps of itself for this is only
hashes of its masked sentences (the facts are already replaced by placeholders), never the text. A sentence that at least
half of the petitions of one kind carry is standard wording of that kind: it is kept as template text with high
confidence. Everything else is still judged on its own. Pure functions, no database."""
import hashlib
import math
from collections import Counter
from typing import Callable, Optional

from app.petition.builder.assemble import masked_text
from app.petition.builder.clauses import sentences_of
from app.petition.builder.known_wording import LEAD_NUMBER, MIN_WORDS
from app.petition.builder.match import normalised
from app.petition.builder.model import Segment

COMMON_SHARE = 0.5  # a sentence is common when at least this share of the petitions of one kind has it...
MIN_PETITIONS = 2   # ...and at least this many have it (so two petitions need to share it, ten need five)
HASH_CHARS = 16


def sentence_hash(sentence: str) -> Optional[str]:
    """A short hash of a sentence with its placeholders and numbering ignored; None for a line too short to be evidence."""
    form = normalised(LEAD_NUMBER.sub("", sentence))
    if len(form.split()) < MIN_WORDS:
        return None
    return hashlib.sha1(form.encode("utf-8")).hexdigest()[:HASH_CHARS]


def fingerprints(segments: list[Segment], hits: dict) -> list[str]:
    """The distinct sentence hashes of a petition's numbered clauses, in order of appearance."""
    seen: dict[str, None] = {}
    for seg in segments:
        if seg.kind != "clause":
            continue
        for line in masked_text(seg, hits[seg.section_id]).split("\n"):
            for sentence in sentences_of(LEAD_NUMBER.sub("", line)):
                digest = sentence_hash(sentence)
                if digest:
                    seen[digest] = None
    return list(seen)


def common_hashes(per_petition: list[list[str]], share: float = COMMON_SHARE) -> set[str]:
    """The sentence hashes carried by at least `share` of these petitions (and at least MIN_PETITIONS of them)."""
    count = len(per_petition)
    if count < MIN_PETITIONS:
        return set()
    needed = max(MIN_PETITIONS, math.ceil(count * share))
    seen = Counter(digest for hashes in per_petition for digest in set(hashes))
    return {digest for digest, times in seen.items() if times >= needed}


def known_from_hashes(common: set[str]) -> Callable[[str], bool]:
    def known(sentence: str) -> bool:
        digest = sentence_hash(sentence)
        return digest is not None and digest in common
    return known
