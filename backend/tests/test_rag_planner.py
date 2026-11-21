"""Planner: the plan, hard versus extracted filters, and the refusal to plan without an access scope."""
import pytest
from pydantic import ValidationError

from app.rag.models import PlannedQuery, RetrievalPlan
from app.rag.retrieval.planner import (NullFilterExtractor, PlanError, SimplePlanner, has_metadata_filters, merge_filters, validate_plan)
from app.rag.settings import RagSettings
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.rag_helpers import QUESTION, context, plan

SCOPE = AccessScope(folders=("clients/raja",))


class FixedExtractor:
    def __init__(self, filters):
        self.filters = filters

    def extract(self, question):
        return self.filters


# ---- the simple planner ----

def test_with_nothing_extracted_the_plan_is_the_original_question_with_dense_and_bm25():
    result = SimplePlanner(RagSettings()).plan(context(access=SCOPE))
    assert [(q.query_id, q.text) for q in result.queries] == [("q0", QUESTION)]  # the original question, unchanged
    assert result.methods == ("dense", "bm25") and result.top_k == 30 and result.metadata_filters is None
    assert result.hard_filters.access == SCOPE


def test_extracted_filters_add_the_two_metadata_filtered_methods():
    extracted = SearchFilters(court="Madras", language="english")
    result = SimplePlanner(RagSettings(), FixedExtractor(extracted)).plan(context(access=SCOPE))
    assert result.methods == ("dense", "bm25", "metadata_dense", "metadata_bm25")
    assert result.metadata_filters.court == "Madras" and result.hard_filters.court is None  # unfiltered searches keep their full recall


def test_the_users_explicit_filters_are_hard_and_apply_to_every_method():
    extracted = SearchFilters(court="Madras")
    result = SimplePlanner(RagSettings(), FixedExtractor(extracted)).plan(context(access=SCOPE, filters={"language": "tamil", "case_number": "WP 5/2024"}))
    for method in result.methods:
        filters = result.filters_for(method)
        assert filters.language == "tamil" and filters.case_number == "WP 5/2024" and filters.access == SCOPE
    assert result.filters_for("metadata_dense").court == "Madras" and result.filters_for("dense").court is None


def test_a_hard_filter_wins_over_a_conflicting_extracted_one_and_the_access_scope_is_never_replaced():
    hard = SearchFilters(court="Family Court", access=SCOPE)
    merged = merge_filters(hard, SearchFilters(court="Madras", language="tamil", access=UNRESTRICTED, document_ids=(4,)))
    assert merged.court == "Family Court" and merged.language == "tamil" and merged.document_ids == (4,) and merged.access == SCOPE
    assert merge_filters(SearchFilters(document_ids=(1,), access=SCOPE), SearchFilters(document_ids=(9,))).document_ids == (1,)


def test_the_access_scope_of_the_user_is_on_every_search_of_every_plan():
    for access in (SCOPE, UNRESTRICTED, AccessScope()):  # a restricted user, an admin, a user who may see nothing
        result = SimplePlanner(RagSettings(), FixedExtractor(SearchFilters(court="x"))).plan(context(access=access))
        assert all(result.filters_for(m).access == access for m in result.methods)


def test_colbert_and_multivector_are_planned_only_when_named_and_enabled(monkeypatch):
    named = RagSettings(search_plan=("dense", "bm25", "colbert", "multivector"))
    assert SimplePlanner(named).plan(context()).methods == ("dense", "bm25")  # off by default
    monkeypatch.setenv("SEARCH_COLBERT_ENABLED", "true")
    assert SimplePlanner(named).plan(context()).methods == ("dense", "bm25", "colbert")
    monkeypatch.setenv("SEARCH_MULTIVECTOR_ENABLED", "true")
    assert SimplePlanner(named).plan(context()).methods == ("dense", "bm25", "colbert", "multivector")
    assert SimplePlanner(RagSettings()).plan(context()).methods == ("dense", "bm25")  # not named: never planned


def test_a_plan_with_no_usable_method_is_refused():
    only_metadata = RagSettings(search_plan=("metadata_dense", "metadata_bm25"))
    with pytest.raises(PlanError, match="no search method"):
        SimplePlanner(only_metadata).plan(context())  # nothing extracted, so neither metadata method applies


def test_the_settings_decide_the_depth_and_the_methods():
    result = SimplePlanner(RagSettings(search_top_k=12, search_plan=("bm25",))).plan(context())
    assert result.methods == ("bm25",) and result.top_k == 12


def test_the_null_extractor_suggests_nothing():
    assert NullFilterExtractor().extract(QUESTION) is None
    assert has_metadata_filters(None) is False and has_metadata_filters(SearchFilters(access=SCOPE)) is False
    assert has_metadata_filters(SearchFilters(court="x")) and has_metadata_filters(SearchFilters(document_ids=(1,)))


# ---- validation ----

def test_a_plan_without_an_access_scope_is_refused_never_run_unrestricted():
    unsafe = RetrievalPlan(queries=(PlannedQuery(query_id="q0", text="x"),), methods=("dense",), top_k=5, hard_filters=SearchFilters(access=None))
    with pytest.raises(PlanError, match="access scope"):
        validate_plan(unsafe)


def test_metadata_filters_must_carry_the_same_access_scope():
    mismatched = plan(methods=("dense", "metadata_dense"), access=SCOPE, metadata=SearchFilters(court="x", access=UNRESTRICTED))
    with pytest.raises(PlanError, match="same access scope"):
        validate_plan(mismatched)


def test_unknown_methods_duplicate_query_ids_and_missing_metadata_filters_are_refused():
    with pytest.raises(PlanError, match="unknown"):
        validate_plan(plan(methods=("dense", "teleport")))
    with pytest.raises(PlanError, match="metadata"):
        validate_plan(plan(methods=("dense", "metadata_dense")))
    duplicate = RetrievalPlan(queries=(PlannedQuery(query_id="q0", text="a"), PlannedQuery(query_id="q0", text="b")), methods=("dense",), top_k=5,
                              hard_filters=SearchFilters(access=SCOPE))
    with pytest.raises(PlanError, match="unique"):
        validate_plan(duplicate)


def test_the_plan_model_rejects_bad_sizes_and_is_immutable():
    with pytest.raises(ValidationError):
        plan(top_k=0)
    with pytest.raises(ValidationError):
        plan(top_k=101)
    with pytest.raises(ValidationError):
        RetrievalPlan(queries=(), methods=("dense",), top_k=5, hard_filters=SearchFilters(access=SCOPE))
    with pytest.raises(ValidationError):
        plan().top_k = 3
    with pytest.raises(ValueError, match="needs metadata filters"):
        plan().filters_for("metadata_dense")


def test_the_question_text_is_not_in_the_plans_repr():
    assert "Rajan" not in repr(plan())
