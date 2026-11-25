"""Multi-query generation (A4 step 6, OFF by default: RAG_QI_MULTI_QUERY_ENABLED).

Extra retrieval queries are made only when the question is likely to benefit (a timeline, comparison, procedure or document lookup, or a
long question), at most RAG_QI_MULTI_QUERY_MAX of them. The rules build them from the question's own words (its content words, the
identifiers it names); with RAG_QI_LLM_ENABLED Claude may suggest more. Every one passes safety.query_problem (no invented number,
entity, advice or legal conclusion) or is dropped, and every one runs with the same caller filters and AccessScope as the original, under the
same live-version conditions (planner.py, search SQL). The original question is always query q0.
"""
from typing import List, Optional, Tuple

from app.rag.models import RagContext
from app.rag.query.models import QueryAnalysis, QueryUsage
from app.rag.query.safety import accept_queries
from app.rag.query.terms import content_terms
from app.rag.settings import RagSettings

BENEFICIAL_TYPES = ("timeline", "comparative", "procedural", "document_lookup")
LONG_QUESTION_TERMS = 6


def beneficial(question: str, analysis: QueryAnalysis) -> bool:
    return analysis.question_type in BENEFICIAL_TYPES or len(content_terms(question)) >= LONG_QUESTION_TERMS


def rule_queries(question: str, analysis: QueryAnalysis) -> List[str]:
    """Queries built only from the question's own words: its content words, and the identifiers it names with them."""
    words = " ".join(content_terms(question))
    queries = [words]
    if analysis.required_identifiers:
        queries.append(" ".join(analysis.required_identifiers))
    if analysis.question_type == "timeline" and words:
        queries.append(words + " date")
    return [q for q in queries if q.strip()]


def generate_queries(ctx: RagContext, settings: RagSettings, model: Optional[object], taken: List[str]) -> Tuple[List[str], QueryUsage, int]:
    """(extra queries, usage after any model call, how many suggestions were rejected as unsafe)."""
    qs, analysis, question, usage = settings.query, ctx.analysis, ctx.request.question, ctx.usage
    if not qs.multi_query_enabled or analysis is None or not beneficial(question, analysis):
        return [], usage, 0
    candidates: List[str] = []
    if model is not None and qs.llm_enabled:
        suggested, usage, _ = model.suggest(ctx, "multi_query", analysis.language, qs.multi_query_max)
        candidates += suggested
    candidates += rule_queries(question, analysis)
    kept, rejected = accept_queries(question, candidates, False, taken)
    return kept[:qs.multi_query_max], usage, rejected
