"""Basic grounding, in code (not hallucination detection). For every citation and claim:
  - the citation's quote must be an exact excerpt (spacing, case and quote style aside) of the source it names; a citation whose quote is not
    in its own source is removed, and a claim left with no such citation is dropped;
  - every number of two or more digits in the claim (dates, amounts, case and section numbers) must appear as a number in its supporting
    sources, so a changed or invented figure drops the claim;
  - a statement made twice is kept once, the first copy that passed every check.
It does not judge whether a claim follows from its quote (no entailment or contradiction detection); that is a later, separate step.
"""
from collections import Counter
from dataclasses import dataclass, field
from typing import List, Mapping, Tuple

from app.rag.models import EvidenceItem, ModelCitation
from app.rag.verification.citations import CheckedClaim
from app.rag.verification.text import number_runs, quote_is_in


@dataclass(frozen=True)
class GroundedClaim:
    text: str
    citations: Tuple[ModelCitation, ...]  # each one verified against its own source

    @property
    def source_ids(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(citation.source_id for citation in self.citations))


@dataclass
class GroundingReport:
    claims: List[GroundedClaim] = field(default_factory=list)
    citations_removed: int = 0
    claims_dropped: int = 0
    reasons: Counter = field(default_factory=Counter)


def is_traceable(quote: str, item: EvidenceItem, min_quote_chars: int) -> bool:
    """The quote is in the text the model saw AND in the chunk as stored (A5): a quote that spans a gap left by compression, or that includes a
    note added by the code (a table's [TABLE ...] line), is not original text and cannot support a claim."""
    return quote_is_in(quote, item.text, min_quote_chars) and quote_is_in(quote, item.original_text or item.text, min_quote_chars)


def check_grounding(checked: List[CheckedClaim], items: Mapping[str, EvidenceItem], min_quote_chars: int) -> GroundingReport:
    report = GroundingReport()
    seen: set = set()
    for entry in checked:
        supported = tuple(c for c in entry.citations if is_traceable(c.quote, items[c.source_id], min_quote_chars))
        report.citations_removed += len(entry.citations) - len(supported)
        if not supported:
            report.claims_dropped += 1
            report.reasons["quote_not_in_cited_source"] += 1
            continue
        source_numbers = set().union(*(number_runs(c.quote) if items[c.source_id].table else number_runs(items[c.source_id].text) for c in supported))
        if number_runs(entry.claim.text) - source_numbers:
            report.claims_dropped += 1
            report.reasons["number_not_in_cited_source"] += 1
            continue
        text = " ".join(entry.claim.text.split())
        if text.casefold() in seen:
            continue  # the same statement again adds nothing
        seen.add(text.casefold())
        report.claims.append(GroundedClaim(text, tuple(ModelCitation(source_id=c.source_id, quote=c.quote.strip()) for c in supported)))
    return report
