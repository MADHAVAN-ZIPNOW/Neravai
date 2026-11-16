"""Standard wording that stored templates of the same petition kind already hold. A sentence of a new petition that
says the same thing (allowing small differences) is standard legal wording by evidence, not by guess, so it is kept
without asking the rules or the model. A sentence that no stored template has is NOT removed for that reason: it is
judged on its own (lawyer-written legal wording stays, a client's story goes). Pure functions, no database."""
import re
from typing import Callable

from app.petition.builder.clauses import sentences_of
from app.petition.builder.match import Candidate, normalised, shingles

SIMILAR_AT = 0.85  # shared 3-word runs / all 3-word runs; two spellings of the same sentence score well above this
MIN_WORDS = 4  # a very short line ("Verified.", "Prayer") matches too easily to count as evidence
LEAD_NUMBER = re.compile(r"^\s*(?:\(?\d{1,3}[.)]|[IVX]{1,5}[.)])\s*")


class KnownWording:
    """Callable: True if the sentence is already standard wording in one of the stored templates."""

    def __init__(self, candidates: list[Candidate]) -> None:
        self._exact: set[str] = set()
        self._shingled: list[tuple[int, set]] = []
        for candidate in candidates:
            for _section_id, text in candidate.sections:
                for line in text.split("\n"):
                    for sentence in sentences_of(LEAD_NUMBER.sub("", line)):
                        form = normalised(sentence)
                        size = len(form.split())
                        if size >= MIN_WORDS and form not in self._exact:
                            self._exact.add(form)
                            self._shingled.append((size, shingles(form)))

    def __len__(self) -> int:
        return len(self._exact)

    def __call__(self, text: str) -> bool:
        form = normalised(LEAD_NUMBER.sub("", text))
        size = len(form.split())
        if size < MIN_WORDS:
            return False
        if form in self._exact:
            return True
        mine = shingles(form)
        return any(abs(size - other) <= max(3, size // 4) and len(mine & theirs) / len(mine | theirs) >= SIMILAR_AT
                   for other, theirs in self._shingled)


def known_from(candidates: list[Candidate]) -> Callable[[str], bool]:
    return KnownWording(candidates)
