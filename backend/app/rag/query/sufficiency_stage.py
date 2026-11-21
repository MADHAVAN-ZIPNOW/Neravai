"""Pipeline stage: the evidence decision before the model is called (rules in sufficiency.py).

sufficient / conflicting  -> the A3 answer path runs (for conflicting, the conflicting chunks are moved to the front so both reach the prompt,
                             and the verify stage makes sure the answer discloses the conflict with both sources cited);
insufficient / needs_refinement -> the refine stage gets one bounded try when RAG_REFINEMENT_ENABLED; otherwise the existing A3 refusal.
"""
from app.rag.models import EvidenceVerdict, RagContext
from app.rag.quality.ordering import pin_order
from app.rag.query.sufficiency import assess
from app.rag.refusals import refuse
from app.rag.settings import RagSettings

REFUSAL_FOR = {"no_evidence": "no_evidence", "not_relevant": "not_in_sources", "identifiers_not_found": "evidence_incomplete",
               "partial_identifiers": "evidence_incomplete"}
PASSING = ("sufficient", "conflicting")


def can_refine(ctx: RagContext, settings: RagSettings) -> bool:
    return settings.refinement_enabled and ctx.usage.refinement_rounds < min(settings.max_refinements, 1)


def apply_assessment(ctx: RagContext, settings: RagSettings) -> RagContext:
    result = assess(ctx.request.question, ctx.analysis, ctx.candidates, settings)
    ctx = ctx.but(sufficiency=result, verdict=EvidenceVerdict(verdict=result.decision, reasons=(result.reason,)))
    if result.conflicting_chunk_ids:
        first = [c for c in ctx.candidates if c.chunk_id in result.conflicting_chunk_ids]
        ctx = ctx.but(candidates=pin_order(first + [c for c in ctx.candidates if c.chunk_id not in result.conflicting_chunk_ids]))
    return ctx


def refusal_for(ctx: RagContext) -> RagContext:
    final = EvidenceVerdict(verdict="insufficient", reasons=(ctx.sufficiency.reason,))
    return refuse(ctx.but(verdict=final), REFUSAL_FOR[ctx.sufficiency.reason])


class SufficiencyStage:
    name = "sufficiency"
    required = True  # fail closed: if the check itself breaks, no answer is generated

    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def enabled(self, settings: RagSettings) -> bool:
        return settings.query.sufficiency_enabled

    def run(self, ctx: RagContext) -> RagContext:
        ctx = apply_assessment(ctx, self.settings)
        if ctx.sufficiency.decision in PASSING or can_refine(ctx, self.settings):
            return ctx
        return refusal_for(ctx)

    def describe(self, ctx: RagContext) -> str:
        s = ctx.sufficiency
        return f"decision={s.decision} reason={s.reason}" if s else "-"
