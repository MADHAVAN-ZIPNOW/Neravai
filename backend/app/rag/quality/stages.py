"""A5 pipeline stages for evidence selection. Both are optional: if one fails, the pipeline is marked degraded and keeps the evidence it had
(the safe direction: nothing is added). Traces hold counts only."""
from typing import Optional

from app.rag.models import RagContext
from app.rag.quality.diversity import diversify
from app.rag.quality.expansion import expand
from app.rag.quality.ordering import pin_order
from app.rag.quality.neighbors import NeighborSource, PostgresNeighborSource
from app.rag.settings import RagSettings


def protected_ids(ctx: RagContext) -> tuple:
    return ctx.sufficiency.conflicting_chunk_ids if ctx.sufficiency else ()


class EvidenceDiversityStage:
    name = "evidence_diversity"
    required = False

    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def enabled(self, settings: RagSettings) -> bool:
        return settings.quality.diversity_enabled

    def run(self, ctx: RagContext) -> RagContext:
        kept, dropped = diversify(ctx.candidates, self.settings, protected_ids(ctx))
        return ctx.but(candidates=pin_order(kept), dropped=ctx.dropped + dropped)

    def describe(self, ctx: RagContext) -> str:
        reasons = [d.reason for d in ctx.dropped]
        return f"near_duplicates={reasons.count('near_duplicate')} section_capped={reasons.count('section_cap')}"


class ExpansionStage:
    name = "expansion"
    required = False

    def __init__(self, settings: RagSettings, source: Optional[NeighborSource] = None) -> None:
        self.settings = settings
        self.source = source or PostgresNeighborSource()

    def enabled(self, settings: RagSettings) -> bool:
        return settings.quality.neighbor_expansion_enabled or settings.quality.parent_section_enabled

    def run(self, ctx: RagContext) -> RagContext:
        q = self.settings.quality
        anchors = [c.chunk_id for c in ctx.candidates[:q.neighbor_anchors]]
        filters = ctx.request.filters.to_filters(ctx.scope.access)  # the caller's filters and the user's scope, never the extracted ones
        rows = self.source.fetch(anchors, filters, q.neighbor_window, q.parent_section_max, q.neighbor_expansion_enabled, q.parent_section_enabled)
        anchor_versions = {c.chunk_id: c.document_version_id for c in ctx.candidates}
        rows = [r for r in rows if ctx.scope.access.allows(r["document_id"], r.get("metadata"))  # defence in depth: the SQL already checked
                and anchor_versions.get(r["anchor_id"]) == r["document_version_id"]]
        expanded = expand(ctx.candidates, rows, ctx.request.question, q.neighbor_anchors, q.neighbor_min_coverage)
        return ctx.but(candidates=pin_order(expanded))

    def describe(self, ctx: RagContext) -> str:
        return f"candidates={len(ctx.candidates)} neighbors={sum(1 for c in ctx.candidates if c.methods == ('neighbor',))}"
