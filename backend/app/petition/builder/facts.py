"""Finds the facts in every section, binds each to a variable name, then finds the other spellings of the same names
and addresses everywhere else in the petition. Output: each paragraph as a list of hits ready to be masked."""
import re
from dataclasses import dataclass
from typing import Optional

from app.petition.builder.detect import Found, find_structured
from app.petition.builder.model import Flag, Para, Segment
from app.petition.builder.names import (ROLE_WORDS, STOP_TA, counsel_facts, court_city, find_addresses, find_people,
                                         labelled_places, marriage_place, party_facts, residence_locality, take_name)
from app.petition.builder.registry import Registry
from app.petition.builder.segment import ROLE, VERSUS, _detail_role
from app.petition.builder.textutil import TAMIL_LETTER

PARTY_STEM = re.compile(r"மனுதாரர|petitioner|respondent", re.I)  # also matches inflected Tamil forms such as மனுதாரருக்கும்
COMMON = {"court", "hindu", "marriage", "petition", "petitioner", "respondent", "india", "tamil", "nadu", "madras", "chennai",
          "street", "road", "nagar", "district", "state", "indian", "christian", "muslim", "male", "female"} | STOP_TA
PERSON_PREFIXES = ("person_name", "petitioner_name", "respondent_name", "advocate_name")
SPAN_VARIABLES = ("_address", "_parentage", "counsel_firm_name", "court_city", "signing_place", "place_")


@dataclass
class Hit:
    found: Found
    value: str
    variable: Optional[str]


def _resolve(found: list[Found]) -> list[Found]:
    """Longest fact first; a fact that overlaps a longer one is dropped (a pincode inside an address, for example)."""
    kept: list[Found] = []
    for item in sorted(found, key=lambda f: (-(f.end - f.start), f.start)):
        if not any(item.start < k.end and k.start < item.end for k in kept):
            kept.append(item)
    return sorted(kept, key=lambda f: f.start)


def _party_block(paras: list[Para]) -> dict[int, list[Found]]:
    """Name lines come before their 'Petitioner' / 'Respondent' line, or share it."""
    out: dict[int, list[Found]] = {}
    pending: list[int] = []
    roles_seen = 0
    for i, para in enumerate(paras):
        text = para.text.strip()
        if VERSUS.match(text) or not text:
            continue
        if ROLE.search(text) and len(text.split()) <= 4:
            role = _detail_role(text)
            for j in pending:
                out[j] = _name_line(paras[j].text, role)
            pending, roles_seen = [], roles_seen + 1
        elif ROLE.search(text):
            out[i] = party_facts(text, _detail_role(text))
        else:
            pending.append(i)
    for n, j in enumerate(pending):  # no role line followed: assume petitioner first, respondent second
        out[j] = _name_line(paras[j].text, "petitioner" if (n + roles_seen) % 2 == 0 else "respondent")
    return out


def _name_line(text: str, role: str) -> list[Found]:
    span = take_name(text, 0)
    if span and (span[1] - span[0]) >= 0.8 * len(text.strip().rstrip(",.")):
        return [Found(span[0], span[1], "person_name", role, 0.8)]
    return party_facts(text, role) or ([Found(span[0], span[1], "person_name", role, 0.7)] if span else [])


def _with_role(found: list[Found], role: str) -> list[Found]:
    """An age written in a party's own paragraph belongs to that party."""
    return [Found(f.start, f.end, f.kind, role, f.confidence) if f.kind == "age" and role else f for f in found]


def _paragraph_found(para: Para, seg: Segment, index: int, party_lines: dict[int, list[Found]]) -> list[Found]:
    text = para.text
    found = find_structured(text)
    if seg.kind == "party_block":
        line = party_lines.get(index, [])
        return _resolve(_with_role(found, next((f.role for f in line if f.role), "")) + line)
    found = _with_role(found, seg.role if seg.kind == "details" else "")
    if seg.kind == "court_heading":
        found += court_city(text)
    elif seg.kind in ("details", "addresses"):
        found += party_facts(text, seg.role)
    else:
        found += find_people(text) + find_addresses(text) + marriage_place(text) + residence_locality(text)
    if seg.kind in ("verification", "addresses", "counsel", "separate"):
        found += labelled_places(text)
    if seg.kind in ("details", "counsel", "separate"):
        found += counsel_facts(text)
    if seg.kind == "addresses":
        found += _address_lines(text, seg.role)
    return _resolve(found)


def _address_lines(text: str, role: str) -> list[Found]:
    """A line of the address list that holds a pincode or several commas is an address."""
    stripped = text.strip()
    if len(stripped) > 15 and (stripped.count(",") >= 2 or re.search(r"\b\d{3}\s?\d{3}\b", stripped)) and not ROLE_WORDS.fullmatch(stripped):
        start = text.index(stripped)
        return [Found(start, start + len(stripped), "address", role, 0.7)]
    return []


def collect(segments: list[Segment], registry: Registry) -> dict[str, list[list[Hit]]]:
    """Per section, per paragraph: the facts found and the variable each one now stands for."""
    result: dict[str, list[list[Hit]]] = {}
    role = ""
    for seg in segments:
        party_lines = _party_block(seg.paras) if seg.kind == "party_block" else {}
        paragraphs: list[list[Hit]] = []
        for index, para in enumerate(seg.paras):
            if seg.kind == "addresses":
                if ROLE.search(para.text) and len(para.text.split()) <= 6:
                    role = _detail_role(para.text)
                seg.role = role
            hits = []
            for found in _paragraph_found(para, seg, index, party_lines):
                value = para.text[found.start:found.end]
                if found.kind in ("place", "person_name") and PARTY_STEM.search(value):
                    continue  # 'the petitioner and the respondent' is not a name or a place
                context = para.text[max(0, found.start - 400):found.start] + "\x00" + para.text[found.end:found.end + 400]
                variable = registry.name_for(found, value, seg.kind, context)
                registry.record(found, value, variable, para.page, seg.section_id)
                hits.append(Hit(found, value, variable))
            paragraphs.append(hits)
        result[seg.section_id] = paragraphs
    return result


def _name_tokens(registry: Registry) -> dict[str, str]:
    """Single words of known names that belong to exactly one variable (a shared surname is left alone)."""
    owners: dict[str, set[str]] = {}
    for variable, values in registry.values.items():
        if not variable.startswith(PERSON_PREFIXES):
            continue
        for value in values:
            for word in re.findall(rf"[A-Za-z{TAMIL_LETTER}]+", value):
                stem = word.rstrip("்") if re.match(rf"[{TAMIL_LETTER}]", word) else word
                if len(stem) >= 4 and stem.lower() not in COMMON:
                    owners.setdefault(stem, set()).add(variable)
    return {token: next(iter(v)) for token, v in owners.items() if len(v) == 1}


def _span_patterns(registry: Registry) -> list[tuple[re.Pattern, str]]:
    out = []
    for variable, values in registry.values.items():
        if variable.endswith(SPAN_VARIABLES) or "_parentage_" in variable or variable.startswith(("address_", "place_")):
            for value in values:
                if len(value.strip()) >= 6:
                    out.append((re.compile(r"\s+".join(re.escape(w) for w in value.split()), re.I), variable))
    return sorted(out, key=lambda p: -len(p[0].pattern))


def _token_pattern(token: str) -> re.Pattern:
    if re.match(rf"[{TAMIL_LETTER}]", token):
        return re.compile(rf"(?<![{TAMIL_LETTER}]){re.escape(token)}[{TAMIL_LETTER}]*")
    return re.compile(rf"(?<![A-Za-z]){re.escape(token)}(?![A-Za-z])", re.I)


def propagate(segments: list[Segment], hits: dict[str, list[list[Hit]]], registry: Registry) -> list[Flag]:
    """Second pass: other spellings of names, addresses, relations and places that the first pass did not catch."""
    patterns = _span_patterns(registry) + [(_token_pattern(t), v) for t, v in sorted(
        _name_tokens(registry).items(), key=lambda kv: -len(kv[0]))]
    flags: list[Flag] = []
    flagged: set[str] = set()
    for seg in segments:
        for para, para_hits in zip(seg.paras, hits[seg.section_id]):
            for pattern, variable in patterns:
                for match in pattern.finditer(para.text):
                    found = Found(match.start(), match.end(), "person_name", "", 0.75)
                    if any(found.start < h.found.end and h.found.start < found.end for h in para_hits):
                        continue
                    para_hits.append(Hit(found, match.group(), variable))
                    registry.record(found, match.group(), variable, para.page, seg.section_id)
                    if re.search(rf"[{TAMIL_LETTER}]", match.group()) and len(match.group().split()) == 1                             and seg.section_id not in flagged:
                        flagged.add(seg.section_id)
                        flags.append(Flag("info", "inflected_name", "A name with a Tamil ending was replaced as a whole word; "
                                          "check the wording around it.", seg.section_id))
            para_hits.sort(key=lambda h: h.found.start)
    return flags


def mask(text: str, hits: list[Hit], marker: str = "{{%s}}") -> str:
    """The paragraph with each fact replaced by its variable (or by [MASKED] for the stored original)."""
    out, last = [], 0
    for hit in sorted(hits, key=lambda h: h.found.start):
        out.append(text[last:hit.found.start])
        out.append("" if hit.variable is None else (marker % hit.variable if "%s" in marker else marker))
        last = hit.found.end
    out.append(text[last:])
    return "".join(out)
