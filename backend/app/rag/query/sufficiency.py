"""Evidence sufficiency, decided in code with explicit rules (thresholds UNTUNED until 15 lawyer-approved golden questions exist).

Order of the rules:
  no candidate at all                                           -> insufficient   (no_evidence)
  no candidate is relevant                                      -> insufficient   (not_relevant)
  every identifier the user named (case number, date, section)  -> needs_refinement (identifiers_not_found)
    is missing from all candidates
  only some of them are found                                   -> needs_refinement (partial_identifiers)
  two documents give different dates (or amounts) in sentences  -> conflicting    (material_fact_conflict)
    about the question
  otherwise                                                     -> sufficient
A candidate is relevant if it contains at least RAG_MIN_TERM_COVERAGE of the question's content words (word forms count), or its dense
similarity is at least RAG_MIN_DENSE_SIMILARITY (this is what lets an English question use a Tamil chunk), or it contains every identifier
the user named. Confidence never compensates: a weak verdict is never turned into "sufficient" here or later.
"""
import re
from typing import Dict, List, Optional, Sequence, Tuple

from app.pipeline.case_metadata import DATE_NUMERIC
from app.rag.models import Candidate
from app.rag.query.models import QueryAnalysis, SufficiencyResult
from app.rag.query.terms import content_terms, coverage
from app.rag.settings import RagSettings
from app.rag.verification.text import number_runs

SENTENCE_BREAK = re.compile(r"(?<=[.!?।])\s+(?=[A-Z஀-௿\"(])|\n+")  # not inside "12.03.2023" or "Rs. 4,500"
AMOUNT = re.compile(r"(?:rs\.?|₹|inr|ரூ\.?)\s*([\d,]+(?:\.\d+)?)", re.I)
AMOUNT_QUESTION = re.compile(r"\b(how much|amount|fee|cost|compensation|maintenance|rent|price|sum)\b|எவ்வளவு|தொகை|கட்டணம்", re.I)
CONFLICT_MIN_COVERAGE = 0.5  # UNTUNED: a sentence is "about the question" if it holds half of its content words


def identifier_found(identifier: str, text: str) -> bool:
    runs = number_runs(identifier)
    return identifier.casefold() in text.casefold() if not runs else runs <= number_runs(text)


def is_relevant(candidate: Candidate, terms: Sequence[str], identifiers: Sequence[str], settings: RagSettings) -> bool:
    if terms and coverage(terms, candidate.content) >= settings.min_term_coverage:
        return True
    if candidate.dense_score is not None and candidate.dense_score >= settings.min_dense_similarity:
        return True
    return bool(identifiers) and all(identifier_found(i, candidate.content) for i in identifiers)


def material_values(sentence: str, amounts: bool) -> List[str]:
    if amounts:
        return [m.replace(",", "") for m in AMOUNT.findall(sentence)]
    return ["%02d.%02d.%s" % (int(d), int(m), y) for d, m, y in DATE_NUMERIC.findall(sentence)]


def matter_of(candidate: Candidate) -> Optional[str]:
    """The matter a chunk belongs to: its client folder, else its case number, else unknown (None: all unknowns count as one, as before).
    A different client's document giving another date is not a conflict (seen with an admin, who can see every client's files)."""
    meta = candidate.metadata or {}
    case = str(meta.get("case_number") or "").strip().lower()
    folder = str(meta.get("folder_path") or "").strip().lower()
    return f"folder:{folder}" if folder else f"case:{case}" if case else None


def find_conflict(question: str, analysis: Optional[QueryAnalysis], relevant: Sequence[Candidate]) -> Tuple[Tuple[int, ...], Dict[int, str]]:
    """Two different documents stating different dates (timeline questions) or amounts (amount questions) in sentences about the question.
    Returns the chunk ids and their exact sentences, or ((), {})."""
    amounts = bool(AMOUNT_QUESTION.search(question))
    if not amounts and (analysis is None or analysis.question_type != "timeline"):
        return (), {}
    terms = content_terms(question)
    named = set(analysis.required_identifiers) if analysis else set()
    seen: Dict[str, Tuple[int, int, str, Optional[str]]] = {}  # value -> (document, chunk, sentence, matter)
    for candidate in relevant:
        for part in SENTENCE_BREAK.split(candidate.content):
            sentence = part.strip()
            if not sentence or coverage(terms, sentence) < CONFLICT_MIN_COVERAGE:
                continue
            for value in material_values(sentence, amounts):
                if value not in named:
                    seen.setdefault(value, (candidate.document_id, candidate.chunk_id, sentence, matter_of(candidate)))
    for value, (doc, chunk, sentence, matter) in seen.items():
        for other, (doc2, chunk2, sentence2, matter2) in seen.items():
            if other != value and doc2 != doc and matter2 == matter:  # only documents of the same matter can contradict each other
                return (chunk, chunk2), {chunk: sentence, chunk2: sentence2}
    return (), {}


def assess(question: str, analysis: Optional[QueryAnalysis], candidates: Sequence[Candidate], settings: RagSettings) -> SufficiencyResult:
    count = len(candidates)
    if not candidates:
        return SufficiencyResult(decision="insufficient", reason="no_evidence")
    terms = content_terms(question)
    identifiers = analysis.required_identifiers if analysis else ()
    relevant = [c for c in candidates if is_relevant(c, terms, identifiers, settings)]
    missing = sum(1 for i in identifiers if not any(identifier_found(i, c.content) for c in candidates))
    base = dict(relevant_chunks=len(relevant), candidates=count, missing_identifiers=missing)
    if len(relevant) < settings.query.min_relevant_chunks:
        return SufficiencyResult(decision="insufficient", reason="not_relevant", **base)
    if identifiers and missing == len(identifiers):
        return SufficiencyResult(decision="needs_refinement", reason="identifiers_not_found", **base)
    if missing:
        return SufficiencyResult(decision="needs_refinement", reason="partial_identifiers", **base)
    chunks, quotes = find_conflict(question, analysis, relevant)
    if chunks:
        return SufficiencyResult(decision="conflicting", reason="material_fact_conflict", conflicting_chunk_ids=chunks, conflict_quotes=quotes, **base)
    return SufficiencyResult(decision="sufficient", reason="relevant_evidence", **base)
