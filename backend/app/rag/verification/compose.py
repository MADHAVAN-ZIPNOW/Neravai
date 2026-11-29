"""Builds the final answer from the claims that passed every check. The text is made only of verified claims, each followed by the [n]
markers of its citations: nothing the model wrote outside a verified claim can reach the user. Confidence is the model's own value,
capped by what the checks found (fixed rules, UNTUNED until 15 lawyer-approved golden questions exist).
"""
import re
from typing import Dict, List, Mapping, Sequence, Tuple

from app.rag.models import Citation, EvidenceItem, EvidencePack
from app.rag.prompting.text_tools import detect_language
from app.rag.verification.grounding import GroundedClaim

LEVELS = {"low": 0, "medium": 1, "high": 2}
NAMES = {value: key for key, value in LEVELS.items()}
CONFLICT_EN = "Note: the sources disagree on this point; see {markers}."
CONFLICT_TA = "குறிப்பு: இந்த விஷயத்தில் ஆதாரங்கள் முரண்படுகின்றன; பார்க்க {markers}."  # PROVISIONAL Tamil wording


MAX_FOLLOW_UPS = 4
FOLLOW_UP_MARKERS = re.compile(r"\s*\[[^\]]*\]")


def clean_follow_ups(suggested: Sequence[str], question: str) -> List[str]:
    """The model's suggested next questions, tidied: single spaces, no [n] markers, no empties, no repeats (nor the question just asked), at most four."""
    asked = " ".join(question.split()).casefold()
    seen, kept = {asked}, []
    for raw in suggested:
        text = " ".join(FOLLOW_UP_MARKERS.sub("", raw).split())
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            kept.append(text)
    return kept[:MAX_FOLLOW_UPS]


def number_markers(claims: Sequence[GroundedClaim]) -> Dict[str, int]:
    """Source id -> marker number, in order of first use."""
    order: Dict[str, int] = {}
    for claim in claims:
        for source_id in claim.source_ids:
            order.setdefault(source_id, len(order) + 1)
    return order


def valid_conflicts(claimed: Sequence[str], markers: Mapping[str, int], items: Mapping[str, EvidenceItem]) -> Tuple[str, ...]:
    """The model's conflict flag counts only if it names at least two different cited sources that are really cited by verified claims."""
    named = [sid for sid in dict.fromkeys(claimed) if sid in markers]
    return tuple(named) if len({items[sid].chunk_id for sid in named}) >= 2 else ()


def answer_text(claims: Sequence[GroundedClaim], markers: Mapping[str, int], conflicts: Sequence[str], question: str) -> str:
    lines: List[str] = [f"{claim.text} " + "".join(f"[{markers[sid]}]" for sid in claim.source_ids) for claim in claims]
    if conflicts:
        tags = ", ".join(f"[{markers[sid]}]" for sid in conflicts)
        notice = CONFLICT_TA if detect_language(question) == "tamil" else CONFLICT_EN
        lines.append(notice.format(markers=tags))
    return "\n".join(lines)


def build_citations(claims: Sequence[GroundedClaim], markers: Mapping[str, int], items: Mapping[str, EvidenceItem]) -> List[Citation]:
    quotes: Dict[str, List[str]] = {sid: [] for sid in markers}
    for claim in claims:
        for citation in claim.citations:
            if citation.quote not in quotes[citation.source_id]:
                quotes[citation.source_id].append(citation.quote)
    return [Citation(marker=number, chunk_id=items[sid].chunk_id, document_id=items[sid].document_id, version=items[sid].version_number,
                     page_start=items[sid].page_start, page_end=items[sid].page_end, section=items[sid].section_title, quotes=quotes[sid],
                     found_by=list(items[sid].found_by))
            for sid, number in sorted(markers.items(), key=lambda pair: pair[1])]


def final_confidence(model_value: str, claims: Sequence[GroundedClaim], items: Mapping[str, EvidenceItem], pack: EvidencePack, *,
                     proposed: int, citations_removed: int, degraded: bool, partial: bool, conflicts: bool, ceiling: str = "high") -> str:
    """The lower of the model's confidence and the cap the evidence allows."""
    cap = LEVELS[ceiling]  # RAG_MAX_CONFIDENCE: no label above this is ever issued
    documents = {items[sid].document_id for claim in claims for sid in claim.source_ids}
    if len(documents) < 2:
        cap = min(cap, LEVELS["medium"])  # one document is one source, however many of its chunks are quoted
    if len(claims) < proposed or citations_removed or degraded or any(item.truncated for item in pack.items):
        cap = min(cap, LEVELS["medium"])
    if partial or conflicts:
        cap = LEVELS["low"]
    return NAMES[min(LEVELS[model_value], cap)]
