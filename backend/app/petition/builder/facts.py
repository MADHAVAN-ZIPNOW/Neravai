"""Finds the facts in every section, binds each to a variable name, then finds the other spellings of the same names
and addresses everywhere else in the petition. Output: each paragraph as a list of hits ready to be masked."""
import re
from dataclasses import dataclass
from typing import Optional

from app.petition.builder.detect import Found, find_structured
from app.petition.builder.model import Flag, Para, Segment
from app.petition.builder.counsel import (advocate_header_role, advocate_line_facts, counsel_facts, district_taluk_facts,
                                           inline_address_facts, is_postal_line, labelled_address_facts, postal_line_facts)
from app.petition.builder.names import (ROLE_WORDS, STOP_TA, court_city, find_addresses, find_people, labelled_places,
                                         marriage_place, named_with_age, party_facts, police_station_facts, residence_locality,
                                         take_name)
from app.petition.builder.registry import Registry
from app.petition.builder.segment import ROLE, VERSUS, _detail_role
from app.petition.builder.textutil import TAMIL_LETTER

PARTY_STEM = re.compile(r"மனுதாரர|petitioner|respondent|plaintiff|defendant|complainant|appellant|பிரதிவாதி", re.I)  # also matches inflected Tamil forms such as மனுதாரருக்கும்
COMMON = {"court", "hindu", "marriage", "petition", "petitioner", "respondent", "india", "tamil", "nadu", "madras", "chennai",
          "street", "road", "nagar", "district", "state", "indian", "christian", "muslim", "male", "female"} | STOP_TA
PERSON_PREFIXES = ("person_name", "petitioner_name", "respondent_name", "advocate_name", "respondent_advocate_name")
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
        if ROLE.search(text):
            role = _detail_role(text)
            for j in pending:  # the lines above a 'Petitioner' / 'Respondent' label describe that party
                out[j] = _name_line(paras[j].text, role)
            pending, roles_seen = [], roles_seen + 1
            if len(text.split()) > 4:  # the label shares its line with other words ('Greenfield District ---- Petitioner / Accused')
                out[i] = [] if is_postal_line(text) else party_facts(text, role)  # an address line is read as an address, not a name
        else:
            pending.append(i)
    for n, j in enumerate(pending):  # no role line followed: assume petitioner first, respondent second
        out[j] = _name_line(paras[j].text, "petitioner" if (n + roles_seen) % 2 == 0 else "respondent")
    return out


DESIGNATION = re.compile(r"^\W*(?:S\.?\s?H\.?\s?O|Station\s+House|(?:Sub[\s-]*)?Inspector|The\s+State|Public\s+Prosecutor|Superintendent)\b", re.I)


def _name_line(text: str, role: str) -> list[Found]:
    """What a party-block line before a 'Petitioner' / 'Respondent' label holds: a name (with an age or relation), a
    police station, or an address line. An officer's designation ('S.H.O.') is not a name."""
    stations = police_station_facts(text)
    if stations:
        return stations
    if DESIGNATION.match(text) or is_postal_line(text):
        return []
    span = take_name(text, 0)
    if span and (span[1] - span[0]) >= 0.8 * len(text.strip().rstrip(",.")):
        return [Found(span[0], span[1], "person_name", role, 0.8)]
    return party_facts(text, role) or ([Found(span[0], span[1], "person_name", role, 0.7)] if span else [])


def _with_role(found: list[Found], role: str) -> list[Found]:
    """An age written in a party's own paragraph belongs to that party."""
    return [Found(f.start, f.end, f.kind, role, f.confidence) if f.kind == "age" and role else f for f in found]


def _enrolment_role(found: list[Found], role: str) -> list[Found]:
    """A Bar Council number belongs to the lawyer of the side whose counsel block it is in."""
    return [Found(f.start, f.end, f.kind, role, f.confidence) if f.kind == "enrolment" and not f.role else f for f in found]


# Where address lines are written one per line. In party details a line that names a person (age, relation, "residing")
# is left to the finer party rules (see NOT_POSTAL in names.py); the lawyer's address lines there are handled here.
POSTAL_KINDS = ("counsel", "separate", "addresses", "verification", "details", "party_block", "court_heading")


def _counsel_roles(paras: list[Para]) -> list[str]:
    """For each paragraph, whose lawyer a counsel block is at that point ('advocate' until a heading says respondent)."""
    roles, current = [], "advocate"
    for para in paras:
        current = advocate_header_role(para.text) or current
        roles.append(current)
    return roles


def _after_counsel_header(paras: list[Para]) -> list[bool]:
    """For each paragraph: has a 'Counsel for ...' heading been seen before it in this section?"""
    seen, flags = False, []
    for para in paras:
        flags.append(seen)
        seen = seen or bool(advocate_header_role(para.text))
    return flags


def _paragraph_found(para: Para, seg: Segment, index: int, party_lines: dict[int, list[Found]],
                     counsel_role: str = "advocate", extra: Optional[list[Found]] = None,
                     in_counsel_block: bool = False) -> list[Found]:
    text = para.text
    found = find_structured(text)
    if seg.kind == "party_block":
        line = party_lines.get(index, [])
        role = next((f.role for f in line if f.role), "") or next((f.role for f in (extra or []) if f.role), "")
        return _resolve(_with_role(found, role) + line + (extra or []) + police_station_facts(text) + named_with_age(text)
                        + find_people(text) + inline_address_facts(text) + labelled_address_facts(text) + district_taluk_facts(text))
    found = _with_role(found, seg.role if seg.kind == "details" else "")
    if seg.kind == "court_heading":
        found += court_city(text) + find_people(text)  # party lines can sit in the heading when the layout has no clear block
    elif seg.kind in ("details", "addresses"):
        found += party_facts(text, seg.role)
    else:
        found += find_people(text) + find_addresses(text) + marriage_place(text) + residence_locality(text)
    found += labelled_places(text)  # a "Place:" label at the start of a line is a signing place in any section
    if seg.kind in ("details", "counsel", "separate"):
        found += counsel_facts(text, counsel_role)
    if seg.kind == "addresses":
        found += _address_lines(text, seg.role)
    found += advocate_line_facts(text, counsel_role, in_counsel_block) + police_station_facts(text) + named_with_age(text)
    found += inline_address_facts(text) + labelled_address_facts(text) + district_taluk_facts(text) + court_city(text) + (extra or [])
    return _resolve(_enrolment_role(found, counsel_role))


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
        counsel_role = "advocate"  # the filing lawyer, until a heading says the lines below are the respondent's counsel
        postal = postal_line_facts([p.text for p in seg.paras], _counsel_roles(seg.paras)) if seg.kind in POSTAL_KINDS else {}
        in_block = _after_counsel_header(seg.paras)
        for index, para in enumerate(seg.paras):
            counsel_role = advocate_header_role(para.text) or counsel_role
            line = postal.get(index)
            if seg.kind == "addresses":
                if ROLE.search(para.text) and len(para.text.split()) <= 6:
                    role = _detail_role(para.text)
                seg.role = role
            hits = []
            for found in _paragraph_found(para, seg, index, party_lines, counsel_role, [line.found] if line else None,
                                          in_block[index]):
                value = para.text[found.start:found.end]
                if found.kind in ("place", "person_name") and PARTY_STEM.search(value):
                    continue  # 'the petitioner and the respondent' is not a name or a place
                context = para.text[max(0, found.start - 400):found.start] + "\x00" + para.text[found.end:found.end + 400]
                # every line of one multi-line address is named by the first line, so they all become the same variable
                same_address = line is not None and found == line.found
                variable = registry.name_for(found, line.group if same_address else value, seg.kind, context)
                registry.record(found, value, variable, para.page, seg.section_id)
                hits.append(Hit(found, value, variable))
            paragraphs.append(hits)
        result[seg.section_id] = paragraphs
    return result


TAMIL_CASE_SUFFIXES = ("ிடமிருந்து", "ிற்கும்", "ுக்கும்", "க்கும்", "ிற்கு", "ுக்கு", "க்கு", "ிடம்", "ுடைய", "ுடன்", "ினால்",
                       "ின்", "ில்", "ால்", "ோடு", "ை")  # endings a Tamil name takes ('...க்கு' to X, X's, with X)
MIN_STEM_CHARS = 4
OWNER_ORDER = ("petitioner_name", "respondent_name", "advocate_name", "respondent_advocate_name")


def _tamil_stem(word: str) -> str:
    """The name without its Tamil case ending, so 'X-க்கு' and plain 'X' are found as the same name."""
    word = word.rstrip("்")
    for suffix in TAMIL_CASE_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM_CHARS:
            return word[:-len(suffix)]
    return word


def _name_tokens(registry: Registry) -> dict[str, str]:
    """Single words of known names, each mapped to the variable that owns it. A word shared by two people (a family name
    that both spouses carry) is still a name, so it is masked too, as the first owner in OWNER_ORDER."""
    owners: dict[str, set[str]] = {}
    for variable, values in registry.values.items():
        if not variable.startswith(PERSON_PREFIXES):
            continue
        for value in values:
            for word in re.findall(rf"[A-Za-z{TAMIL_LETTER}]+", value):
                stem = _tamil_stem(word) if re.match(rf"[{TAMIL_LETTER}]", word) else word
                if len(stem) >= MIN_STEM_CHARS and stem.lower() not in COMMON:
                    owners.setdefault(stem, set()).add(variable)
    rank = {name: i for i, name in enumerate(OWNER_ORDER)}
    return {token: min(variables, key=lambda v: (rank.get(v, len(rank)), v)) for token, variables in owners.items()}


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
