"""The checks every built template must pass. A sweep first removes any fact that slipped through (a spelling the first
passes missed); then independent checks prove no original fact is left, no recognisable fact pattern is left, and the
template still fills in with sample values. A failed check blocks saving: the model is never trusted to be right."""
import re
from dataclasses import dataclass
from typing import Optional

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
               "document", "original", "copy", "fees", "suits", "valuation", "number", "list", "place", "that", "hereby", "above"}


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


def check_no_facts_left(segments: list[TemplateSegment], registry: Registry) -> Check:
    text = norm(" ".join(strip_placeholders(s.text) for s in segments if s.section_type != "ai_generated_section"))
    leaked = {fact.kind for fact in registry.facts if len(norm(fact.value)) >= MIN_VALUE_CHARS and norm(fact.value) in text}
    if leaked:
        return Check("no original fact is left in the template", "fail", "Facts still present, by type: " + ", ".join(sorted(leaked)))
    tokens = {t for fact in registry.facts if fact.kind == "person_name" for t in norm(fact.value).split() if len(t) >= 5}
    left = [t for t in tokens if t in text.split()]
    if left:
        return Check("no original fact is left in the template", "warn", f"{len(left)} word(s) of removed names still appear; check them.")
    return Check("no original fact is left in the template", "pass")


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
    checks = [check_no_facts_left(segments, registry), check_no_patterns(segments), check_render(segments, registry.specs),
              check_sections(segments), check_names(segments)]
    if paragraph_texts:
        checks.append(check_reading(paragraph_texts))
    if extraction_notes:
        checks.append(Check("the text was read cleanly from the file", "warn", "; ".join(extraction_notes)[:300]))
    return checks
