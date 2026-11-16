"""The checks every built template must pass. A sweep first removes any fact that slipped through (a spelling the first
passes missed); then independent checks prove no original fact is left, no recognisable fact pattern is left, and the
template still fills in with sample values. A failed check blocks saving: the model is never trusted to be right."""
import re
from dataclasses import dataclass
from typing import Optional

from app.petition.builder.counsel import is_postal_line
from app.petition.builder.detect import Found, find_structured
from app.petition.builder.model import TemplateSegment
from app.petition.builder.registry import Registry
from app.petition.builder.textutil import PLACEHOLDER, norm, strip_placeholders
from app.petition.builder.vocabulary import VariableSpec

MIN_VALUE_CHARS = 4  # shorter values (an age, a door number) are too common to search for as text
RESIDUAL_BLOCKERS = {"date", "amount", "phone", "email", "aadhaar", "pan", "case_number", "case_year", "fir_number",
                     "enrolment", "vehicle", "pincode"}
LEGAL_WORDS = {"hindu", "marriage", "act", "court", "hon'ble", "honble", "petitioner", "respondent", "section", "order", "rule",
               "code", "civil", "procedure", "india", "tamil", "nadu", "judge", "high", "district", "sub", "family", "magistrate",
               "article", "constitution", "indian", "evidence", "criminal", "negotiable", "instruments", "limitation", "special",
               "vs", "versus", "verification", "prayer", "affidavit", "advocate", "counsel", "documents", "madras", "date",
               "document", "original", "copy", "fees", "suits", "valuation", "number", "list", "place", "that", "hereby", "above",
               "branch", "nagar", "street", "road", "colony", "village", "taluk", "district", "post", "city", "town",
               "மாவட்டம்", "வட்டம்", "கிராமம்", "தெரு", "வீதி", "சந்து", "நகர்", "அஞ்சல்", "கிளை",  # address words, never a name
               "accused", "complainant", "judicial", "munsif", "bail", "police", "station", "offence", "arrest", "custody", "remand",
               "surety", "bond", "prosecution", "sessions", "writ", "respondent", "petitioner", "appellant", "plaintiff", "defendant"}


@dataclass
class Check:
    name: str
    status: str  # 'pass', 'warn' or 'fail'
    details: str = ""


def _pieces(text: str) -> list[tuple[bool, str]]:
    """(is_placeholder, text) pieces, so a sweep never rewrites a placeholder."""
    out, last = [], 0
    for match in PLACEHOLDER.finditer(text):
        out.append((False, text[last:match.start()]))
        out.append((True, match.group()))
        last = match.end()
    out.append((False, text[last:]))
    return out


def _sweep_known(piece: str, registry: Registry) -> tuple[str, int]:
    count = 0
    values = [(v, var) for var, raws in registry.values.items() for v in raws if len(norm(v)) >= MIN_VALUE_CHARS]
    for value, variable in sorted(values, key=lambda p: -len(p[0])):
        pattern = re.compile(r"\s+".join(re.escape(w) for w in value.split()), re.I)
        piece, n = pattern.subn("{{%s}}" % variable, piece)
        count += n
    return piece, count


def _sweep_patterns(piece: str, registry: Registry, section_id: str) -> tuple[str, int]:
    """Facts of a recognisable shape that are still in the text become generic variables."""
    count = 0
    for found in reversed(find_structured(piece)):
        if found.kind in ("age",) or (found.kind == "number" and len(piece[found.start:found.end]) < 11):
            continue
        value = piece[found.start:found.end]
        variable = registry.name_for(Found(found.start, found.end, found.kind, "", found.confidence), value, "", piece)
        registry.record(found, value, variable, 0, section_id)
        piece = piece[:found.start] + ("" if variable is None else "{{%s}}" % variable) + piece[found.end:]
        count += 1
    return piece, count


def sweep(segments: list[TemplateSegment], registry: Registry) -> int:
    """Removes leftover facts from the template text. Returns how many were found."""
    total = 0
    for seg in segments:
        if seg.section_type == "ai_generated_section":
            continue
        rebuilt = []
        for is_placeholder, piece in _pieces(seg.text):
            if not is_placeholder and piece.strip():
                piece, n1 = _sweep_known(piece, registry)
                piece, n2 = _sweep_patterns(piece, registry, seg.section_id)
                total += n1 + n2
            rebuilt.append(piece)
        seg.text = "".join(rebuilt)
        seg.variables = list(dict.fromkeys(PLACEHOLDER.findall(seg.text)))
    return total


def leaked_name_words(segments: list[TemplateSegment], registry: Registry) -> list[str]:
    """Words of removed names that are still in the fixed text (a place word taken for a name does not count)."""
    text = norm(" ".join(strip_placeholders(s.text) for s in segments if s.section_type != "ai_generated_section"))
    tokens = {t for fact in registry.facts if fact.kind == "person_name" for t in norm(fact.value).split() if len(t) >= 5}
    place_words = {t for fact in registry.facts if fact.kind in ("place", "address", "police_station") for t in norm(fact.value).split()}
    return [t for t in tokens if t in text.split() and t not in LEGAL_WORDS and t not in place_words]


def check_no_facts_left(segments: list[TemplateSegment], registry: Registry) -> Check:
    text = norm(" ".join(strip_placeholders(s.text) for s in segments if s.section_type != "ai_generated_section"))
    leaked = {fact.kind for fact in registry.facts if len(norm(fact.value)) >= MIN_VALUE_CHARS and norm(fact.value) in text}
    if leaked:
        return Check("no original fact is left in the template", "fail", "Facts still present, by type: " + ", ".join(sorted(leaked)))
    left = leaked_name_words(segments, registry)
    if left:  # a word of a name that was removed is still in the text: the worst failure, so it blocks saving
        where = [s.section_id for s in segments if s.section_type != "ai_generated_section"
                 and any(t in norm(strip_placeholders(s.text)).split() for t in left)]
        return Check("no original fact is left in the template", "fail",
                     f"{len(left)} word(s) of removed names still appear, in: {', '.join(where[:6])}.")
    return Check("no original fact is left in the template", "pass")


ADDRESS_CUE_WORDS = {"taluk", "taluka", "district", "street", "road", "nagar", "colony", "village", "lane", "cross", "post", "door"}


def _address_left(line: str) -> bool:
    """A line that still reads like a postal address. If part of it was already replaced by a placeholder, the cue words that
    are left ('District', 'Street') are only wording, so it counts only when a place name (a capitalised word) is still there."""
    plain = strip_placeholders(line)
    if not is_postal_line(plain):
        return False
    if "{{" not in line:
        return True
    names = re.findall(r"(?<![A-Za-z])[A-Z][a-z]{2,}", plain)
    return any(n.lower() not in LEGAL_WORDS and n.lower() not in ADDRESS_CUE_WORDS for n in names)


def check_no_address_lines(segments: list[TemplateSegment]) -> Check:
    """A line that still reads like a postal address (door number, street, village, post, taluk, district, pincode)."""
    lines = sum(1 for seg in segments if seg.section_type != "ai_generated_section"
                for line in seg.text.split("\n") if _address_left(line))
    return Check("no address line is left in the template", "fail" if lines else "pass",
                 f"{lines} line(s) in the template still look like an address." if lines else "")


def _generic(registry: Registry, kind: str, value: str, section_id: str) -> str:
    found = Found(0, len(value), kind, "", 0.6)
    variable = registry.name_for(found, value, "", value)
    registry.record(found, value, variable, 0, section_id)
    return "{{%s}}" % variable


def repair(segments: list[TemplateSegment], registry: Registry) -> int:
    """A second removal pass for what the checks still find: every address line becomes one address placeholder, and every
    left-over word of a removed name becomes a person placeholder. Returns how many pieces were removed."""
    count = 0
    leaked = leaked_name_words(segments, registry)
    for seg in segments:
        if seg.section_type == "ai_generated_section":
            continue
        lines = []
        for line in seg.text.split("\n"):
            if _address_left(line):
                line, count = _generic(registry, "address", strip_placeholders(line).strip() or line, seg.section_id), count + 1
            for word in leaked:
                pattern = re.compile(r"(?<![\w{])" + re.escape(word) + r"(?![\w}])", re.I)
                line, n = pattern.subn(lambda _m: _generic(registry, "person_name", word, seg.section_id), line)
                count += n
            lines.append(line)
        seg.text = "\n".join(lines)
        seg.variables = list(dict.fromkeys(PLACEHOLDER.findall(seg.text)))
    return count


def check_no_patterns(segments: list[TemplateSegment]) -> Check:
    found: dict[str, int] = {}
    for seg in segments:
        if seg.section_type == "ai_generated_section":
            continue
        for hit in find_structured(strip_placeholders(seg.text)):
            found[hit.kind] = found.get(hit.kind, 0) + 1
    blockers = {k: v for k, v in found.items() if k in RESIDUAL_BLOCKERS}
    if blockers:
        return Check("no date, amount, ID or case number is left", "fail", ", ".join(f"{k} x{v}" for k, v in blockers.items()))
    if found:
        return Check("no date, amount, ID or case number is left", "warn", ", ".join(f"{k} x{v}" for k, v in found.items()))
    return Check("no date, amount, ID or case number is left", "pass")


def check_render(segments: list[TemplateSegment], specs: dict[str, VariableSpec]) -> Check:
    """Fills every placeholder with its sample value; nothing may be left unfilled."""
    context = {k: (s.example or "x") for k, s in specs.items()}
    left = set()
    for seg in segments:
        filled = PLACEHOLDER.sub(lambda m: context.get(m.group(1), m.group()), seg.text)
        left |= set(PLACEHOLDER.findall(filled))
    return Check("the template fills in with sample values", "fail" if left else "pass",
                 "No sample value for: " + ", ".join(sorted(left)) if left else "")


def check_sections(segments: list[TemplateSegment]) -> Check:
    names = " ".join(s.section_id for s in segments)
    missing = [n for n in ("court_heading", "petition_title", "prayer", "verification") if n not in names]
    return Check("the usual sections are present", "warn" if missing else "pass",
                 "Not found: " + ", ".join(missing) if missing else "")


def check_names(segments: list[TemplateSegment]) -> Check:
    """Capitalised English words in the fixed text that are not legal terms may be names the first passes missed."""
    suspects: set[str] = set()
    for seg in segments:
        if seg.section_type == "ai_generated_section":
            continue
        for sentence in re.split(r"[.\n]", strip_placeholders(seg.text)):
            for word in re.findall(r"(?<!^)(?<=\s)[A-Z][a-z]{3,}\b", sentence.strip()):
                if word.lower() not in LEGAL_WORDS:
                    suspects.add(word)
    return Check("no unrecognised names in the fixed text", "warn" if suspects else "pass",
                 f"{len(suspects)} capitalised word(s) to check: " + ", ".join(sorted(suspects)[:8]) if suspects else "")


def check_reading(paragraph_texts: list[str]) -> Check:
    """Words run together (no spaces) mean the file's text was not read cleanly, so names and dates may be missed."""
    long_run = sum(1 for t in paragraph_texts if any(len(w) > 40 for w in t.split()))
    share = long_run / max(len(paragraph_texts), 1)
    if share > 0.05:
        return Check("the text was read with normal spacing", "fail", f"{long_run} paragraph(s) have words run together; "
                     "upload the DOCX version or a cleaner PDF")
    return Check("the text was read with normal spacing", "warn" if long_run else "pass",
                 f"{long_run} paragraph(s) have very long words; check them" if long_run else "")


def run_all(segments: list[TemplateSegment], registry: Registry, extraction_notes: Optional[list[str]] = None,
            paragraph_texts: Optional[list[str]] = None) -> list[Check]:
    checks = [check_no_facts_left(segments, registry), check_no_address_lines(segments), check_no_patterns(segments),
              check_render(segments, registry.specs), check_sections(segments), check_names(segments)]
    if paragraph_texts:
        checks.append(check_reading(paragraph_texts))
    if extraction_notes:
        checks.append(Check("the text was read cleanly from the file", "warn", "; ".join(extraction_notes)[:300]))
    return checks
