"""Pipeline stage: query understanding plus safe filter extraction. The trace gets codes and names only, never a value from the question."""
from app.rag.models import RagContext
from app.rag.observability.tracing import span
from app.rag.query.filters import extract_filters
from app.rag.query.understanding import understand
from app.rag.refusals import refuse
from app.rag.settings import RagSettings


def describe(ctx: RagContext) -> str:
    a = ctx.analysis
    flags = [name for name, on in (("advice", a.requests_legal_advice), ("ambiguous", a.ambiguous), ("general_law", not a.answerable_from_documents),
                                   ("compound", a.needs_decomposition)) if on]
    return (f"lang={a.language} type={a.question_type} flags={','.join(flags) or '-'} filters={','.join(a.filters_applied) or '-'} "
            f"skipped={','.join(a.filters_skipped) or '-'}")


class UnderstandStage:
    name = "understand"
    required = False  # without it the original question is searched as in A3

    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def enabled(self, settings: RagSettings) -> bool:
        return settings.query.understanding_enabled

    def run(self, ctx: RagContext) -> RagContext:
        if ctx.analysis is not None:
            return ctx  # already understood (a sub-question run, or the caller supplied it)
        analysis = understand(ctx.request.question)
        if self.settings.query.extraction_enabled:
            with span("rag.understand.filters") as traced:
                filters, applied, skipped = extract_filters(analysis, ctx.request.filters.to_filters(ctx.scope.access))
                traced.set(rag__count__filters_applied=len(applied), rag__count__filters_skipped=len(skipped))  # names stay in the stage detail
            analysis = analysis.model_copy(update={"filters": filters, "filters_applied": applied, "filters_skipped": skipped})
        if analysis.requests_legal_advice and not self.settings.allow_legal_advice:
            # refused by code, before any search or model call: a model may otherwise "answer" an advice question with facts
            return refuse(ctx.but(analysis=analysis), "advice_not_permitted")
        return ctx.but(analysis=analysis)

    def describe(self, ctx: RagContext) -> str:
        return describe(ctx) if ctx.analysis else "-"
