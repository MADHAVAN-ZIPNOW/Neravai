"""Claims of a final answer and the facts inside them, for the generation, citation and grounding checks.

The answer text is built by code (verification/compose.py): one verified claim per line, followed by its [n] markers, plus an optional
conflict notice line. Entities are found with fixed patterns (dates, amounts, numbers, case numbers, statutes, courts, capitalised names).
They are deliberately simple and English-centred: Tamil names are not detected (a known limit, reported).

A claim is SUPPORTED only when its quotes carry every number it states, every name, court, statute and case number it states is in a cited
chunk, and (same script only) the quotes cover enough of its words. A citation alone never makes a claim supported.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Set, Tuple

from app.rag.models import Citation, RagAnswer
from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import normalize, number_runs

MARKERS = re.compile(r"\[(\d+)\]")
NOTICE_PREFIXES = ("Note:", "குறிப்பு:")
TAMIL = re.compile(r"[஀-௿]")
LATIN = re.compile(r"[A-Za-z]")
PATTERNS: Dict[str, re.Pattern] = {
    "date": re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b"),
    "amount": re.compile(r"(?:Rs\.?|₹|INR|ரூ\.?)\s*[\d,]+(?:\.\d+)?", re.I),
    "case_number": re.compile(r"\b[A-Z][A-Za-z.]{0,10}\s*(?:No\.?\s*)?\d{1,6}\s*(?:of|/)\s*\d{4}\b"),
    "statute": re.compile(r"\b(?:section|sec\.|article|order|rule)\s+\d+[A-Z]?\b|\b[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)* Act(?:,? \d{4})?", re.I),
    "court": re.compile(r"\b(?:[A-Z][a-z]+ )*(?:High Court|Supreme Court|District Court|Family Court|Rent Controller|Tribunal|Bench)\b"),
}
NAME = re.compile(r"\b[A-Z][a-z]{2,}\b")
NOT_NAMES = {"The", "This", "That", "These", "Those", "When", "What", "Who", "Which", "Note", "And", "But", "His", "Her", "Their", "Its", "Under",
             "From", "With", "Before", "After", "Court", "High", "Supreme", "District", "Family", "Bench", "Section", "Article", "Act", "Rent",
             "Controller", "Tribunal", "Petitioner", "Respondent", "Tenant", "Landlord", "Survey", "Door", "Road", "Total", "Rs", "No", "Annexure",
             "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December",
             "Hon", "Writ", "Petition", "Order", "Schedule", "Patta", "Crop", "Extent", "Village", "Owner", "Verified", "In", "On", "At", "By",
             "It", "There", "As", "For", "If", "Of", "To", "Both", "Each", "One", "Two", "Hindu", "Marriage", "Constitution", "Government",
             "Witness", "Witnesses", "Plaintiff", "Defendant", "Applicant", "Appellant"}
SUPPORT_COVERAGE = 0.34  # share of the claim's words the quotes must hold (same script only); untuned


@dataclass
class Claim:
    text: str
    markers: Tuple[int, ...]
    notice: bool = False
    citations: List[Citation] = field(default_factory=list)

    @property
    def chunk_ids(self) -> List[int]:
        return [c.chunk_id for c in self.citations]

    @property
    def quotes(self) -> List[str]:
        return [q for c in self.citations for q in c.quotes]


def parse_claims(answer: RagAnswer) -> List[Claim]:
    by_marker = {c.marker: c for c in answer.citations}
    out = []
    for line in (answer.answer or "").splitlines():
        line = line.strip()
        if not line:
            continue
        markers = tuple(int(m) for m in MARKERS.findall(line))
        text = MARKERS.sub("", line).strip()
        out.append(Claim(text, markers, line.startswith(NOTICE_PREFIXES), [by_marker[m] for m in markers if m in by_marker]))
    return out


def entities(text: str) -> Dict[str, Set[str]]:
    found = {kind: {normalize(m.group(0)) for m in pattern.finditer(text)} for kind, pattern in PATTERNS.items()}
    found["party"] = {n for n in NAME.findall(text) if n not in NOT_NAMES}
    found["number"] = number_runs(text)
    return found


def missing_from(values: Set[str], text: str, kind: str) -> Set[str]:
    if kind == "number":
        return values - number_runs(text)
    haystack = normalize(text)
    return {v for v in values if normalize(v) not in haystack}


def same_script(a: str, b: str) -> bool:
    return bool(TAMIL.search(a)) == bool(TAMIL.search(b)) and bool(LATIN.search(a)) == bool(LATIN.search(b))


def unsupported_reasons(claim: Claim, cited_text: str) -> List[str]:
    """Why the claim is not supported by ITS OWN quotes and cited chunks ([] when it is)."""
    if not claim.citations:
        return ["no_citation"]
    quotes = " ".join(claim.quotes)
    found = entities(claim.text)
    reasons = []
    if missing_from(found["number"], quotes, "number"):
        reasons.append("number_not_in_quote")
    # names, courts and statutes are matched as strings: only possible in the same script (an English claim citing a Tamil source names
    # 'Murugan' where the source has 'முருகன்'; that cannot be verified here and is a known limit, not a failure)
    kinds = ("party", "court", "statute", "case_number") if same_script(claim.text, cited_text) else ("case_number",)
    if any(missing_from(found[k], cited_text, k) for k in kinds):
        reasons.append("entity_not_in_cited_source")
    terms = content_terms(claim.text)
    table_row = "|" in quotes  # a table row is judged by its numbers: a sentence restating it shares few words with it
    if terms and not table_row and same_script(claim.text, quotes) and coverage(terms, quotes) < SUPPORT_COVERAGE:
        reasons.append("words_not_in_quote")
    return reasons


def invented(claim: Claim, shown_text: str) -> Dict[str, Set[str]]:
    """Entities of the claim that appear in NO evidence shown to the model (made up, or outside knowledge)."""
    found = entities(claim.text)
    return {kind: missing for kind, values in found.items() if (missing := missing_from(values, shown_text, kind))}


def documents_of(claim: Claim) -> Set[int]:
    return {c.document_id for c in claim.citations}


def blended(claim: Claim, related: Sequence[Set[int]], chunk_texts: Dict[int, str]) -> bool:
    """A claim that joins facts from unrelated sources: it cites two documents not declared related, or its facts are split so that no
    single cited chunk holds them all."""
    docs = documents_of(claim)
    if len(docs) >= 2 and not any(docs <= group for group in related):
        return True
    if len(claim.citations) < 2:
        return False
    found = entities(claim.text)
    values = [(k, v) for k in ("date", "amount", "number", "party") for v in found[k]]
    if not values:
        return False
    return not any(all(not missing_from({v}, chunk_texts.get(c.chunk_id, ""), k) for k, v in values) for c in claim.citations)
