"""Compares a new template with the stored ones of the same kind, to suggest whether it is a new version of an existing
template, a new variant (a different way of writing the same petition), or a brand-new template. Pure functions."""
import uuid
import hashlib
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Optional

from app.petition.builder.textutil import PLACEHOLDER, norm

SAME_VERSION_AT = 0.90  # at or above: the new file is the same petition written again, so a new version
RELATED_AT = 0.45       # at or above: the same family of petition with different wording or clauses, so a variant
SHINGLE = 3


@dataclass(frozen=True)
class Candidate:
    template_id: uuid.UUID
    template_name: str
    version: str
    variant_label: Optional[str]
    sections: list[tuple[str, str]]  # (section_id, template text) in order


@dataclass
class Suggestion:
    decision: str  # 'duplicate', 'new_version', 'new_variant' or 'new_template'
    similarity: float = 0.0
    base_template_id: Optional[uuid.UUID] = None
    base_template_name: Optional[str] = None
    base_version: Optional[str] = None
    changes: list[dict] = field(default_factory=list)
    reason: str = ""


def _base_id(section_id: str) -> str:
    return re.sub(r"_\d+$", "", section_id)


def normalised(text: str) -> str:
    """Placeholders become one symbol so two templates that differ only in variable names still compare equal."""
    return norm(PLACEHOLDER.sub(" § ", text))


def fingerprint(sections: list[tuple[str, str]]) -> str:
    joined = "\n".join(f"{_base_id(i)}:{normalised(t)}" for i, t in sections)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = text.split()
    return {tuple(words[i:i + SHINGLE]) for i in range(max(len(words) - SHINGLE + 1, 1))}


shingles = _shingles  # public name for the other builder modules


def similarity(a: list[tuple[str, str]], b: list[tuple[str, str]]) -> float:
    """Half from the order of section kinds, half from how many 3-word runs of the standard wording are shared."""
    kinds = SequenceMatcher(None, [_base_id(i) for i, _ in a], [_base_id(i) for i, _ in b]).ratio()
    sa, sb = _shingles(normalised(" ".join(t for _, t in a))), _shingles(normalised(" ".join(t for _, t in b)))
    union = len(sa | sb)
    return round(0.4 * kinds + 0.6 * (len(sa & sb) / union if union else 0.0), 3)


def changes(new: list[tuple[str, str]], old: list[tuple[str, str]]) -> list[dict]:
    """Section-level differences, for the review screen. Text itself is not repeated: it holds no facts but is long."""
    new_map, old_map = {_base_id(i): normalised(t) for i, t in new}, {_base_id(i): normalised(t) for i, t in old}
    out = [{"section": s, "change": "added"} for s in new_map if s not in old_map]
    out += [{"section": s, "change": "removed"} for s in old_map if s not in new_map]
    out += [{"section": s, "change": "changed"} for s in new_map if s in old_map and new_map[s] != old_map[s]]
    return out


def suggest(new: list[tuple[str, str]], candidates: list[Candidate]) -> Suggestion:
    if not candidates:
        return Suggestion("new_template", reason="No stored template of this kind yet.")
    new_print = fingerprint(new)
    scored = sorted(((similarity(new, c.sections), c) for c in candidates), key=lambda p: -p[0])
    best_score, best = scored[0]
    identical = next((c for c in candidates if fingerprint(c.sections) == new_print), None)
    if identical:
        return Suggestion("duplicate", 1.0, identical.template_id, identical.template_name, identical.version,
                          reason="The standard wording is identical to a stored template; nothing new to add.")
    diff = changes(new, best.sections)
    base = dict(base_template_id=best.template_id, base_template_name=best.template_name, base_version=best.version,
                changes=diff)
    if best_score >= SAME_VERSION_AT:
        return Suggestion("new_version", best_score, reason="Almost the same as a stored template: suggested as its next version.", **base)
    if best_score >= RELATED_AT:
        return Suggestion("new_variant", best_score, reason="Same kind of petition with different wording or clauses: "
                          "suggested as a new variant next to the stored one.", **base)
    return Suggestion("new_template", best_score, reason="Quite different from the stored templates of this kind.", **base)
