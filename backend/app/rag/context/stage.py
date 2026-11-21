"""Context stage: evidence caps, then the token budget. With no evidence at all the pipeline ends here with a refusal: the model is never
called without sources."""
from app.rag.context.builder import ContextBuilder
from app.rag.context.tokens import TokenizerUnavailable
from app.rag.models import EvidenceVerdict, RagContext
from app.rag.refusals import refuse
from app.rag.retrieval.diversity import select_evidence
from app.rag.settings import RagSettings


class ContextStage:
    name = "context"
    required = True

    def __init__(self, settings: RagSettings, builder: ContextBuilder) -> None:
        self.settings, self.builder = settings, builder

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        selection = select_evidence(ctx.candidates, self.settings)
        ctx = ctx.but(candidates=selection.kept, dropped=ctx.dropped + selection.dropped)
        if not ctx.candidates:
            return refuse(ctx.but(verdict=EvidenceVerdict(verdict="insufficient", reasons=("no_evidence",))), "no_evidence")
        try:
            protected = ctx.sufficiency.conflict_quotes if ctx.sufficiency else {}
            pack = self.builder.build(ctx.request.question, ctx.candidates, ctx.trace_id, protected)
        except TokenizerUnavailable:
            return refuse(ctx, "tokenizer_unavailable")
        if not pack.items:
            return refuse(ctx.but(evidence=pack), "context_too_large")
        return ctx.but(evidence=pack)


class UnavailableStage:
    """Stands in for the context and generate stages when the system cannot answer at all (for example the tokenizer is missing)."""
    name = "context"
    required = True

    def __init__(self, code: str) -> None:
        self.code = code

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        return refuse(ctx, self.code)
