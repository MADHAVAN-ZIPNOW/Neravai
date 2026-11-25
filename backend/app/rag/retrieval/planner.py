"""Planning: turn a request into a RetrievalPlan. The simple planner uses the original question and the request's filters.

Filters, in two kinds:
- hard filters: the user's explicit filters plus the access scope. Every search carries them, so no search can return what the user
  excluded or may not see. The access scope is mandatory: a plan without one is refused (deny by default), never run unrestricted.
- extracted filters: what a FilterExtractor suggests from the question (Phase B; none yet). They are uncertain, so only the
  metadata-filtered searches use them, on top of the hard filters; the unfiltered searches keep the full recall.
The metadata-filtered methods are therefore planned only when the extractor found something to filter on.
"""
import dataclasses
from typing import Any, Optional, Protocol

from app.rag.models import PlannedQuery, RagContext, RetrievalPlan
from app.rag.settings import KNOWN_METHODS, RagSettings
from app.search import config as search_config
from app.search.filters import SearchFilters

QUERY_ID = "q0"
FILTER_FIELDS = ("court", "case_number", "document_type", "language", "folder", "date", "date_from", "date_to", "version")


def kg_on() -> bool:
    """KG_ENABLED=1 (default off). Unreadable KG settings mean off."""
    from app.kg import settings as kg_settings
    try:
        return kg_settings.load().enabled
    except kg_settings.KgSettingsError:
        return False


class PlanError(ValueError):
    """The plan cannot be run safely (a programming or configuration error, not a user error)."""


class Planner(Protocol):
    def plan(self, ctx: RagContext) -> RetrievalPlan: ...


class FilterExtractor(Protocol):
    """Suggests filters from the question text. Phase B implements this; until then nothing is suggested."""

    def extract(self, question: str) -> Optional[SearchFilters]: ...


class NullFilterExtractor:
    def extract(self, question: str) -> Optional[SearchFilters]:
        return None


def has_metadata_filters(filters: Optional[SearchFilters]) -> bool:
    """True when the filters narrow by something other than access."""
    if filters is None:
        return False
    return any(getattr(filters, name) is not None for name in FILTER_FIELDS) or bool(filters.document_ids)


def merge_filters(hard: SearchFilters, extracted: SearchFilters) -> SearchFilters:
    """Extracted filters fill in what the hard filters leave open. Where both say something, the hard filter wins; access is always the hard one."""
    values: dict = {name: getattr(hard, name) if getattr(hard, name) is not None else getattr(extracted, name) for name in FILTER_FIELDS}
    values["document_ids"] = hard.document_ids or extracted.document_ids
    return dataclasses.replace(hard, **values)


def validate_plan(plan: RetrievalPlan) -> None:
    """Refuse a plan that could run a search without the access scope, or with an unknown method. Called by the planner and again by the
    orchestrator, so a plan built any other way is checked too."""
    unknown = [m for m in plan.methods if m not in KNOWN_METHODS]
    if unknown:
        raise PlanError(f"unknown search method(s): {unknown}")
    if plan.hard_filters.access is None:
        raise PlanError("the plan has no access scope: refusing to search without one")
    if plan.metadata_filters is not None and plan.metadata_filters.access != plan.hard_filters.access:
        raise PlanError("the metadata filters must carry the same access scope as the hard filters")
    if any(m.startswith("metadata_") for m in plan.methods) and plan.metadata_filters is None:
        raise PlanError("a metadata-filtered method is planned but there are no metadata filters")
    if len({q.query_id for q in plan.queries}) != len(plan.queries):
        raise PlanError("query ids must be unique")


class SimplePlanner:
    def __init__(self, settings: RagSettings, extractor: Optional[FilterExtractor] = None) -> None:
        self.settings = settings
        self.extractor = extractor or NullFilterExtractor()

    def plan(self, ctx: RagContext) -> RetrievalPlan:
        hard = ctx.request.filters.to_filters(ctx.scope.access)
        extracted = self.extractor.extract(ctx.request.question)
        metadata = merge_filters(hard, extracted) if has_metadata_filters(extracted) else None
        methods = tuple(m for m in self.settings.search_plan if self.available(m, metadata))
        if methods and kg_on() and "kg" not in methods:
            methods += ("kg",)           # a secondary list: added only when KG_ENABLED=1, never replacing a configured method
        if not methods:
            raise PlanError("no search method is available for this request")
        plan = RetrievalPlan(queries=(PlannedQuery(query_id=QUERY_ID, text=ctx.request.question),), methods=methods,
                             top_k=self.settings.search_top_k, hard_filters=hard, metadata_filters=metadata)
        validate_plan(plan)
        return plan

    @staticmethod
    def available(method: str, metadata_filters: Optional[Any]) -> bool:
        if method.startswith("metadata_"):
            return metadata_filters is not None
        if method == "colbert":
            return search_config.colbert_enabled()
        if method == "multivector":
            return search_config.multivector_enabled()
        return True
