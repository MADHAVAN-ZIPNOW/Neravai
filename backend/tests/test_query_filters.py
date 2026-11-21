"""A4 step 2: safe entity and metadata filters. Extracted filters only narrow the metadata searches; the caller and the AccessScope always win."""
import dataclasses
from datetime import date

import pytest

from app.rag.models import RagContext, RagRequest
from app.rag.query.filters import extract_filters
from app.rag.query.models import QueryAnalysis, QueryUsage
from app.rag.query.planner import QueryPlanner
from app.rag.query.understand_stage import UnderstandStage
from app.rag.query.understanding import understand
from app.rag.retrieval.planner import PlanError
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.rag_answer_helpers import scope, settings

RAJA = AccessScope(folders=("clients/raja",))


def extract(question, **hard):
    return extract_filters(understand(question), SearchFilters(access=RAJA, **hard))


def test_explicit_document_type_language_and_year_become_metadata_filters():
    filters, applied, skipped = extract("Show me Tamil petitions about encroachment from 2023")
    assert applied == ("document_type", "language", "date_range") and skipped == ()
    assert (filters.document_type, filters.language, filters.date_from, filters.date_to) == ("petition", "tamil", date(2023, 1, 1), date(2023, 12, 31))
    assert filters.access == RAJA  # the caller's scope, always


def test_a_date_in_a_question_is_a_fact_to_find_not_a_filter():
    filters, applied, _ = extract("What did the notice dated 12.03.2023 say?")
    assert filters is None and applied == ()


def test_a_year_outside_a_request_for_documents_is_not_applied():
    filters, applied, skipped = extract("What happened to the notice in 2023?")
    assert filters is None and "date_range" in skipped


def test_uncertain_and_ambiguous_candidates_are_skipped():
    assert extract("What does the petition say about the fee?")[2] == ("document_type",)  # singular: not a request for petitions
    filters, applied, skipped = extract("Compare WP 1234/2024 with HMOP 55/2023")
    assert "case_number" in skipped and "case_number" not in applied  # two case numbers: which one? neither
    assert extract("Explain the order in Tamil")[0] is None  # "in Tamil" may be the answer language


def test_a_single_explicit_case_number_and_court_are_applied():
    filters, applied, _ = extract("What did the Madras High Court decide in W.P. No. 1234 of 2024?")
    assert applied == ("case_number", "court") and (filters.case_number, filters.court) == ("WP 1234/2024", "High Court")


def test_the_callers_filter_always_wins_over_an_extracted_one():
    filters, applied, skipped = extract("Show me Tamil petitions from 2023", language="english", date_from=date(2020, 1, 1))
    assert filters.language == "english" and filters.date_from == date(2020, 1, 1) and filters.date_to is None
    assert "language" in skipped and "date_range" in skipped and applied == ("document_type",)


def test_extracted_filters_keep_every_caller_filter_and_can_only_narrow():
    hard = SearchFilters(access=RAJA, folder="case1", document_ids=(7,))
    filters, _, _ = extract_filters(understand("Show me Tamil petitions"), hard)
    assert (filters.folder, filters.document_ids, filters.access) == ("case1", (7,), RAJA)


# ---- the planner: the extracted filters can never carry their own access ----

def ctx_for(question, access=RAJA, filters=None, usage=None, analysis=None):
    ctx = RagContext(request=RagRequest(question=question, filters=filters or {}), scope=scope(access=access), usage=usage or QueryUsage())
    return ctx.but(analysis=analysis) if analysis else UnderstandStage(settings()).run(ctx)


def test_q0_is_always_the_original_question_and_extracted_filters_reach_only_the_metadata_searches():
    question = "Show me Tamil petitions about encroachment from 2023"
    plan = QueryPlanner(settings()).plan(ctx_for(question))
    assert plan.queries[0].query_id == "q0" and plan.queries[0].text == question
    assert plan.methods == ("dense", "bm25", "metadata_dense", "metadata_bm25")
    assert plan.filters_for("dense") == SearchFilters(access=RAJA) == plan.filters_for("bm25")
    assert plan.filters_for("metadata_dense").language == "tamil" and plan.filters_for("metadata_bm25").access == RAJA


def test_an_extracted_filter_carrying_a_wider_access_scope_is_not_believed():
    forged = QueryAnalysis(filters=SearchFilters(court="High Court", access=UNRESTRICTED), filters_applied=("court",))
    plan = QueryPlanner(settings()).plan(ctx_for("anything about the court", analysis=forged))
    assert plan.filters_for("metadata_dense").access == RAJA and plan.filters_for("metadata_dense").court == "High Court"
    assert all(plan.filters_for(m).access == RAJA for m in plan.methods)


def test_an_extracted_filter_cannot_override_a_caller_filter_even_if_forged():
    forged = QueryAnalysis(filters=SearchFilters(language="tamil", case_number="HMOP 55/2023", access=RAJA))
    plan = QueryPlanner(settings()).plan(ctx_for("x y z", filters={"language": "english"}, analysis=forged))
    assert plan.filters_for("metadata_dense").language == "english" and plan.filters_for("dense").case_number is None


def test_without_extracted_filters_no_metadata_search_is_planned():
    plan = QueryPlanner(settings()).plan(ctx_for("When was the notice sent?"))
    assert plan.methods == ("dense", "bm25") and plan.metadata_filters is None


def test_the_plan_respects_the_retrieval_call_budget():
    config = settings(query=settings().query.model_copy(update={"max_retrieval_calls": 5}))
    forged = QueryAnalysis(rewrite="notice sent date", extra_queries=("notice timeline", "notice dispatch"))
    plan = QueryPlanner(config).plan(ctx_for("When was the notice sent?", analysis=forged))
    assert [q.query_id for q in plan.queries] == ["q0", "q1"]  # 2 methods x 2 queries = 4 <= 5; a third query would need 6
    with pytest.raises(PlanError, match="budget"):
        QueryPlanner(config).plan(ctx_for("When was the notice sent?", usage=QueryUsage(retrieval_calls=4)))


def test_the_understand_stage_traces_names_and_codes_never_values():
    stage = UnderstandStage(settings())
    ctx = stage.run(RagContext(request=RagRequest(question="Show me Tamil petitions in WP 1234/2024 from 2023"), scope=scope(access=RAJA)))
    detail = stage.describe(ctx)
    assert "filters=" in detail and "case_number" in detail
    for value in ("1234", "2024", "2023", "petition ", "WP"):
        assert value not in detail
    assert "Tamil" not in repr(ctx.analysis) and "1234" not in repr(ctx.analysis)


def test_extraction_can_be_switched_off():
    config = settings(query=settings().query.model_copy(update={"extraction_enabled": False}))
    ctx = UnderstandStage(config).run(RagContext(request=RagRequest(question="Show me Tamil petitions"), scope=scope(access=RAJA)))
    assert ctx.analysis.filters is None and ctx.analysis.filters_applied == ()


def test_search_filters_are_plain_dataclasses_so_replace_keeps_unrelated_fields():
    assert dataclasses.replace(SearchFilters(access=RAJA, folder="a"), language="tamil").folder == "a"
