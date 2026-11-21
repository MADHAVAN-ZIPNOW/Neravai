"""Safe attributes for the request span and for spans timed elsewhere (search runs). Codes and counts only."""
import hashlib
from typing import Optional

from app.rag.generation.providers import model_name
from app.rag.models import RagAnswer, RagContext, RetrievalResult
from app.rag.observability.tracing import Span, record_span
from app.rag.settings import RagSettings

SEARCH_STATUS = {"ok": "success", "timeout": "timeout", "error": "failure", "circuit_open": "failure", "skipped": "skipped"}


def config_fingerprint(settings: RagSettings) -> str:
    """A short hash of every setting that can change an answer (the operations block excluded): which configuration answered."""
    return hashlib.sha256(settings.model_dump_json(exclude={"ops"}).encode("utf-8")).hexdigest()[:16]


def annotate_request(root: Span, ctx: Optional[RagContext], answer: RagAnswer, cache: str, settings: RagSettings, fingerprint: str) -> None:
    refused = answer.refusal is not None
    reason = (ctx.stop_reason if ctx is not None else None) if refused else None
    root.set_attributes({
        "rag.answer.status": answer.status, "rag.answer.confidence": answer.confidence, "rag.refusal.reason": reason or ("refused" if refused else None),
        "rag.cache.outcome": cache, "rag.citations": len(answer.citations), "rag.degraded": answer.retrieval.degraded,
        "rag.language": ctx.analysis.language if ctx is not None and ctx.analysis else None,
        "rag.retrieval_calls": ctx.usage.retrieval_calls if ctx is not None else 0,
        "gen_ai.request.model": model_name(settings), "rag.prompt.version": settings.prompt_version, "rag.config.fingerprint": fingerprint,
        "gen_ai.usage.input_tokens": answer.model.prompt_tokens if answer.model else None,
        "gen_ai.usage.output_tokens": answer.model.output_tokens if answer.model else None,
        "rag.claims.proposed": answer.grounding.claims_proposed if answer.grounding else None,
        "rag.claims.dropped": answer.grounding.claims_dropped if answer.grounding else None,
        "rag.citations.removed": answer.grounding.citations_removed if answer.grounding else None,
    })
    if answer.status == "unavailable":
        root.mark("timeout" if reason and "timeout" in reason else "failure", reason or "unavailable")
    elif cache == "hit":
        root.mark("cache_hit")


def trace_searches(result: RetrievalResult) -> None:
    """One finished span per search run (they ran in worker threads, where no span can be opened)."""
    for run in result.runs:
        record_span("rag.search", run.latency_ms, SEARCH_STATUS.get(run.status, "failure"), run.error_type,
                    rag__search__method=run.method, rag__search__status=run.status, rag__search__attempts=run.attempts,
                    rag__search__hits=run.hit_count, rag__search__dependency=run.dependency, rag__breaker__state=run.breaker_state)
