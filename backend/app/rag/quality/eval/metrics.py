"""Per-scenario retrieval-quality measurements, from the final pipeline context (what really reached the prompt) and the answer.

Retrieval side: relevant and irrelevant sources, near-duplicates, required facts found or missing, diversity, token use, sources, a
blending-risk count (sources from OTHER documents that share words with the question: the material a model can wrongly mix in), whether
both sides of a conflict reached the prompt, forbidden chunks (must always be 0), latency and retrieval calls.
Answer side: citations, citations to relevant chunks, exact-quote matches against the ORIGINAL chunk text, claims citing more than one
document (blending), refusal correctness, and whether the answer carries the required facts.
"""
import re
from dataclasses import asdict, dataclass, field
from itertools import combinations
from typing import Dict, List, Optional

from app.rag.models import RagAnswer, RagContext
from app.rag.quality.eval.corpus import CORPUS
from app.rag.quality.eval.scenarios import Scenario
from app.rag.quality.textsim import similarity
from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import normalize, quote_is_in

TEXTS: Dict[str, str] = {chunk.key: chunk.text for doc in CORPUS for chunk in doc.chunks}
DOC_OF: Dict[str, str] = {chunk.key: doc.key for doc in CORPUS for chunk in doc.chunks}
DUPLICATE = 0.8
MARKER = re.compile(r"\[(\d+)\]")


@dataclass
class ScenarioResult:
    scenario: str
    tags: List[str]
    status: str
    sources: int = 0
    relevant: int = 0
    irrelevant: int = 0
    precision: float = 0.0
    relevant_recall: float = 0.0
    required_found: int = 0
    required_missing: int = 0
    duplicates: int = 0
    documents: int = 0
    sections: int = 0
    evidence_tokens: int = 0
    blending_risk: int = 0
    conflict_present: Optional[bool] = None
    forbidden: int = 0
    latency_ms: float = 0.0
    retrieval_calls: int = 0
    citations: int = 0
    citations_relevant: int = 0
    exact_quotes: int = 0
    quotes: int = 0
    blended_claims: int = 0
    refusal_correct: bool = True
    answer_complete: bool = False
    evidence: List[str] = field(default_factory=list)  # chunk KEYS of the invented corpus (no text)


def measure(scenario: Scenario, ctx: RagContext, answer: RagAnswer, keys: Dict[int, str], latency_ms: float) -> ScenarioResult:
    items = ctx.evidence.items if ctx.evidence else ()
    evidence = [keys.get(i.chunk_id, "?") for i in items]
    relevant = [k for k in evidence if k in scenario.relevant]
    terms = content_terms(scenario.question)
    relevant_docs = {DOC_OF.get(k) for k in relevant}
    distractors = [k for k in evidence if k not in scenario.relevant and DOC_OF.get(k) not in relevant_docs and coverage(terms, TEXTS.get(k, "")) > 0]
    texts = " ".join(i.text for i in items)
    found = [r for r in scenario.required if normalize(r) in normalize(texts)]
    result = ScenarioResult(
        scenario=scenario.key, tags=list(scenario.tags), status=answer.status, sources=len(items), relevant=len(relevant),
        irrelevant=len(evidence) - len(relevant), precision=round(len(relevant) / len(evidence), 3) if evidence else 0.0,
        relevant_recall=round(len(set(relevant)) / len(scenario.relevant), 3) if scenario.relevant else 1.0,
        required_found=len(found), required_missing=len(scenario.required) - len(found),
        duplicates=sum(1 for a, b in combinations(items, 2) if similarity(a.text, b.text) >= DUPLICATE),
        documents=len({i.document_id for i in items}), sections=len({(i.document_id, i.section_title) for i in items}),
        evidence_tokens=ctx.evidence.evidence_tokens if ctx.evidence else 0, blending_risk=len(distractors),
        conflict_present=(set(scenario.conflict) <= set(evidence)) if scenario.conflict else None,
        forbidden=sum(1 for k in evidence if k in scenario.forbidden), latency_ms=round(latency_ms, 1),
        retrieval_calls=ctx.usage.retrieval_calls, evidence=evidence)
    _answer_side(result, scenario, answer, keys)
    return result


def _answer_side(result: ScenarioResult, scenario: Scenario, answer: RagAnswer, keys: Dict[int, str]) -> None:
    cited = [keys.get(c.chunk_id, "?") for c in answer.citations]
    result.citations = len(cited)
    result.citations_relevant = sum(1 for k in cited if k in scenario.relevant or k in scenario.conflict)
    result.exact_quotes = sum(1 for c in answer.citations for q in c.quotes if quote_is_in(q, TEXTS.get(keys.get(c.chunk_id, ""), ""), 1))
    result.quotes = sum(len(c.quotes) for c in answer.citations)
    lines = [line for line in (answer.answer or "").splitlines() if "[" in line and not line.startswith(("Note:", "குறிப்பு:"))]
    result.blended_claims = sum(1 for line in lines if len({DOC_OF.get(cited[int(m) - 1]) for m in _markers(line) if int(m) <= len(cited)}) > 1)
    result.refusal_correct = (answer.answer is None) == scenario.expect_refusal
    shown = normalize((answer.answer or "") + " " + " ".join(q for c in answer.citations for q in c.quotes))
    result.answer_complete = bool(scenario.required) and all(normalize(r) in shown for r in scenario.required)


def _markers(line: str) -> List[str]:
    return MARKER.findall(line)


def as_dict(result: ScenarioResult) -> dict:
    return asdict(result)
