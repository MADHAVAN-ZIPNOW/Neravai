"""Verify stage: the code-side checks that decide whether the model's reply may become an answer.

Order: refusal handling, citation validation (exists, authorised, live), grounding (quote and numbers), then the answer is composed from
the claims that survived. No claim left means a refusal: there is no path that returns text the checks did not pass.
"""
from typing import Optional

from app.rag.models import EvidenceVerdict, GroundingInfo, ModelInfo, RagAnswer, RagContext
from app.rag.observability.tracing import span
from app.rag.refusals import refuse, retrieval_info
from app.rag.settings import RagSettings
from app.rag.verification.citations import ChunkVisibility, PostgresChunkVisibility, check_citations
from app.rag.verification.compose import answer_text, build_citations, clean_follow_ups, final_confidence, number_markers, valid_conflicts
from app.rag.verification.conflicts import code_conflict_citations
from app.rag.verification.grounding import GroundedClaim, check_grounding

MODEL_REFUSAL_CODES = {"none": "not_in_sources", "not_in_sources": "not_in_sources", "question_unclear": "question_unclear",
                       "advice_not_permitted": "advice_not_permitted", "unsafe_request": "unsafe_request"}


class VerifyStage:
    name = "verify"
    required = True

    def __init__(self, settings: RagSettings, visibility: Optional[ChunkVisibility] = None) -> None:
        self.settings = settings
        self.visibility = visibility or PostgresChunkVisibility()

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        generation, pack = ctx.generation, ctx.evidence
        if generation is None or pack is None:
            return refuse(ctx, "generation_invalid")
        output = generation.output
        if output.status == "insufficient_evidence" and not output.claims:
            code = self._refusal_code(ctx, output.refusal_reason)
            disclosed = self._conflict_only(ctx) if code == "not_in_sources" else None
            return ctx.but(answer=disclosed) if disclosed else refuse(ctx, code)
        if not output.claims:
            return refuse(ctx, "no_valid_citation")
        proposed = len(output.claims)
        with span("rag.verify.citation_extraction") as traced:
            items = {item.source_id: item for item in pack.items}
            traced.set(rag__claims__proposed=proposed, rag__citations=sum(len(c.citations) for c in output.claims))
        with span("rag.verify.citation_validation") as traced:
            visible = self.visibility.visible([(item.chunk_id, item.document_version_id) for item in pack.items], ctx.scope.access)
            cited = check_citations(output.claims, items, visible)
            traced.set(rag__citations__removed=cited.citations_removed, rag__claims__dropped=cited.claims_dropped)
        with span("rag.verify.grounding") as traced:
            grounded = check_grounding(cited.claims, items, self.settings.min_quote_chars)
            traced.set(rag__claims__kept=len(grounded.claims), rag__grounding__dropped=len(cited.claims) - len(grounded.claims),
                       rag__citations__removed=grounded.citations_removed)
        info = GroundingInfo(claims_proposed=proposed, claims_kept=len(grounded.claims),
                             claims_dropped=proposed - len(grounded.claims),
                             citations_removed=cited.citations_removed + grounded.citations_removed)
        if not grounded.claims:
            return refuse(ctx, "no_valid_citation" if not cited.claims else "not_grounded", info)
        return ctx.but(answer=self._answer(ctx, grounded.claims, items, info, proposed, visible))

    def _conflict_only(self, ctx: RagContext) -> Optional[RagAnswer]:
        """The model found nothing to state, but the code found two documents that disagree on the material fact: say exactly that, with
        both sentences as checked citations and a fixed notice. No model text is used. None when there is no such conflict."""
        items = {item.source_id: item for item in ctx.evidence.items}
        visible = self.visibility.visible([(item.chunk_id, item.document_version_id) for item in ctx.evidence.items], ctx.scope.access)
        forced = code_conflict_citations(ctx, items, visible)
        if not forced:
            return None
        sides = [GroundedClaim("", (c,)) for c in forced]
        markers = number_markers(sides)
        generation = ctx.generation
        return RagAnswer(answer=answer_text([], markers, tuple(markers), ctx.request.question), status="conflicting", confidence="low", partial=True,
                         citations=build_citations(sides, markers, items), retrieval=retrieval_info(ctx), grounding=GroundingInfo(),
                         verdict=EvidenceVerdict(verdict="conflicting", reasons=("code_detected_conflict",)),
                         model=ModelInfo(model=generation.model, prompt_version=generation.prompt_version, prompt_tokens=generation.prompt_tokens,
                                         output_tokens=generation.output_tokens), trace_id=ctx.trace_id)

    def _refusal_code(self, ctx: RagContext, reason: str) -> str:
        """The model's refusal reason, except that a question the code recognised as a request for legal advice is refused as such
        (a model tends to call it 'not in the sources')."""
        code = MODEL_REFUSAL_CODES[reason]
        advice = ctx.analysis is not None and ctx.analysis.requests_legal_advice and not self.settings.allow_legal_advice
        return "advice_not_permitted" if advice and code == "not_in_sources" else code

    def _answer(self, ctx: RagContext, claims, items, info: GroundingInfo, proposed: int, visible) -> RagAnswer:
        with span("rag.verify.conflict_disclosure") as traced:
            forced = code_conflict_citations(ctx, items, visible)  # A4: a conflict the code found is always disclosed, both sources cited
            traced.set(rag__conflicts=len(forced))
        with span("rag.verify.answer_construction"):
            return self._compose(ctx, claims, items, info, proposed, forced)

    def _compose(self, ctx: RagContext, claims, items, info: GroundingInfo, proposed: int, forced) -> RagAnswer:
        generation, pack = ctx.generation, ctx.evidence
        output = generation.output
        markers = number_markers(list(claims) + [GroundedClaim("", (c,)) for c in forced])
        conflicts = tuple(dict.fromkeys(c.source_id for c in forced)) or valid_conflicts(output.conflicting_source_ids, markers, items)
        partial = output.status == "insufficient_evidence"
        confidence = final_confidence(output.confidence, claims, items, pack, proposed=proposed, citations_removed=info.citations_removed,
                                      degraded=ctx.degraded, partial=partial or (output.status == "conflicting_evidence" and not conflicts),
                                      conflicts=bool(conflicts), ceiling=self.settings.max_confidence)
        verdict = EvidenceVerdict(verdict="conflicting" if conflicts else "sufficient", reasons=("claims_verified",))
        return RagAnswer(answer=answer_text(claims, markers, conflicts, ctx.request.question), status="conflicting" if conflicts else "answered",
                         confidence=confidence, partial=partial, citations=build_citations(list(claims) + [GroundedClaim("", (c,)) for c in forced], markers, items),
                         retrieval=retrieval_info(ctx), verdict=verdict, grounding=info,
                         follow_up_questions=clean_follow_ups(output.follow_up_questions, ctx.request.question),
                         model=ModelInfo(model=generation.model, prompt_version=generation.prompt_version, prompt_tokens=generation.prompt_tokens,
                                         output_tokens=generation.output_tokens), trace_id=ctx.trace_id)
