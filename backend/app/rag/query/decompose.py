"""Query decomposition (A4 step 7, OFF by default: RAG_QI_DECOMPOSITION_ENABLED).

Only a compound question is split (understanding.compound_parts: "compare A, B and C on X", or several questions in one), into at most
RAG_QI_DECOMPOSITION_MAX sub-questions built from the question's own words; with RAG_QI_LLM_ENABLED Claude may propose the split for a
compound question the rules cannot split. Every sub-question passes safety.query_problem. A simple question is never decomposed.

Each sub-question then runs through the WHOLE pipeline on its own (same caller filters, same AccessScope, live-version filtering, sufficiency,
and the A3 citation, quote, grounding and refusal checks), and combine() joins the verified sub-answers: the combined text holds only the
sub-question, verified claims with renumbered [n] markers, or a fixed refusal sentence. No sub-answer text is ever trusted without those
checks, and nothing here is logged.
"""
import re
from typing import Dict, List, Optional, Sequence, Tuple

from app.rag.models import Citation, GroundingInfo, ModelInfo, RagAnswer, RagContext, RetrievalInfo
from app.rag.query.models import QueryUsage
from app.rag.query.safety import accept_queries
from app.rag.query.understanding import compound_parts, understand
from app.rag.response_models import EvidenceVerdict
from app.rag.settings import RagSettings

MARKER = re.compile(r"\[(\d+)\]")
LEVELS = {"low": 0, "medium": 1, "high": 2}


def sub_questions(ctx: RagContext, settings: RagSettings, model: Optional[object]) -> Tuple[List[str], QueryUsage]:
    qs, question, usage = settings.query, ctx.request.question, ctx.usage
    if not qs.decomposition_enabled:
        return [], usage
    analysis = ctx.analysis or understand(question)
    if not analysis.needs_decomposition and analysis.question_type != "comparative":
        return [], usage  # simple questions are never decomposed
    parts = compound_parts(question)
    if len(parts) < 2 and model is not None and qs.llm_enabled:
        parts, usage, _ = model.suggest(ctx, "decompose", analysis.language, qs.decomposition_max)
    kept, _ = accept_queries(question, parts, False, [])
    kept = kept[:qs.decomposition_max]
    return (kept if len(kept) >= 2 else []), usage


def _renumber(answer: RagAnswer, merged: Dict[int, Citation]) -> str:
    mapping: Dict[int, int] = {}
    for citation in answer.citations:
        current = merged.get(citation.chunk_id)
        if current is None:
            current = citation.model_copy(update={"marker": len(merged) + 1, "quotes": list(citation.quotes)})
        else:
            current = current.model_copy(update={"quotes": current.quotes + [q for q in citation.quotes if q not in current.quotes]})
        merged[citation.chunk_id] = current
        mapping[citation.marker] = current.marker
    return MARKER.sub(lambda m: f"[{mapping[int(m.group(1))]}]" if int(m.group(1)) in mapping else "", answer.answer or "")


def combine(trace_id: str, subs: Sequence[str], answers: Sequence[RagAnswer]) -> RagAnswer:
    """One answer from verified sub-answers. If none was answered, the most serious refusal stands (unavailable first)."""
    answered = [a for a in answers if a.answer]
    if not answered:
        worst = next((a for a in answers if a.status == "unavailable"), answers[0])
        return worst.model_copy(update={"trace_id": trace_id})
    merged: Dict[int, Citation] = {}
    lines: List[str] = []
    for number, (sub, answer) in enumerate(zip(subs, answers), start=1):
        lines.append(f"{number}. {sub}")
        lines.append(_renumber(answer, merged) if answer.answer else (answer.refusal.reason if answer.refusal else ""))
    partial = len(answered) < len(answers) or any(a.partial for a in answered)
    confidence = min((a.confidence for a in answered if a.confidence in LEVELS), key=LEVELS.get, default="low")
    conflicting = any(a.status == "conflicting" for a in answered)
    grounding = GroundingInfo(**{f: sum(getattr(a.grounding, f) for a in answered if a.grounding) for f in GroundingInfo.model_fields})
    models = [a.model for a in answers if a.model]
    model = ModelInfo(model=models[0].model, prompt_version=models[0].prompt_version, prompt_tokens=sum(m.prompt_tokens for m in models),
                      output_tokens=sum(m.output_tokens for m in models)) if models else None
    retrieval = RetrievalInfo(methods_used=sorted({m for a in answers for m in a.retrieval.methods_used}), degraded=any(a.retrieval.degraded for a in answers),
                              failed_components=sorted({c for a in answers for c in a.retrieval.failed_components}))
    return RagAnswer(answer="\n".join(line for line in lines if line), status="conflicting" if conflicting else "answered",
                     confidence="low" if partial else confidence, partial=partial,
                     citations=sorted(merged.values(), key=lambda c: c.marker), retrieval=retrieval,
                     verdict=EvidenceVerdict(verdict="conflicting" if conflicting else "sufficient", reasons=("decomposed",)),
                     refusal=None, grounding=grounding, model=model, trace_id=trace_id)
