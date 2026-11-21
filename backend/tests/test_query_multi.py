"""A4 step 6: multi-query generation, off by default, bounded, checked, and always under the same filters and scope."""
import json

from app.rag.models import RagContext, RagRequest
from app.rag.query.llm import QueryModel
from app.rag.query.multi_query import beneficial, generate_queries, rule_queries
from app.rag.query.planner import QueryPlanner
from app.rag.query.rewrite_stage import RewriteStage
from app.rag.query.settings import QuerySettings
from app.rag.query.understand_stage import UnderstandStage
from app.rag.query.understanding import understand
from app.search.access import AccessScope
from tests.rag_answer_helpers import FakeLlm, WordCounter, scope, settings

RAJA = AccessScope(folders=("clients/raja",))
TIMELINE = "When was the encroachment notice in W.P. No. 1234 of 2024 sent to the respondent?"


def ctx_for(question, config, llm=None, filters=None):
    ctx = UnderstandStage(config).run(RagContext(request=RagRequest(question=question, filters=filters or {}), scope=scope(access=RAJA)))
    model = QueryModel(config, llm, WordCounter()) if llm else None
    return RewriteStage(config, model).run(ctx)


def on(**query):
    return settings(query=QuerySettings(multi_query_enabled=True, **query))


def suggesting(*queries):
    return FakeLlm(json.dumps({"status": "ok", "queries": list(queries)}))


def test_multi_query_is_off_by_default():
    assert QuerySettings().multi_query_enabled is False
    ctx = ctx_for(TIMELINE, settings())
    assert ctx.analysis.extra_queries == ()


def test_simple_questions_are_not_expanded():
    assert not beneficial("What does the petition say?", understand("What does the petition say?"))
    assert ctx_for("What does the petition say?", on()).analysis.extra_queries == ()


def test_beneficial_questions_get_rule_queries_from_their_own_words():
    analysis = understand(TIMELINE)
    assert beneficial(TIMELINE, analysis)
    assert rule_queries(TIMELINE, analysis) == ["encroachment notice sent respondent", "WP 1234/2024",
                                                "encroachment notice sent respondent date"]
    ctx = ctx_for(TIMELINE, on())
    assert 1 <= len(ctx.analysis.extra_queries) <= 3


def test_the_configured_maximum_is_never_exceeded_even_when_the_model_suggests_more():
    llm = suggesting("encroachment notice dispatch", "notice to respondent", "notice postal receipt", "notice sent timeline", "notice delivery")
    ctx = ctx_for(TIMELINE, on(llm_enabled=True, multi_query_max=2), llm)
    assert len(ctx.analysis.extra_queries) <= 2 + 1  # the cap, plus at most the one model rewrite
    multi = [c for c in llm.calls if c[1]["properties"]["queries"]["maxItems"] == 2]
    assert multi  # the model was told the cap in the schema too


def test_unsafe_suggestions_are_dropped_and_counted():
    llm = suggesting("notice sent on 20.03.2023", "encroachment notice dispatch", "should the respondent reply to the notice", "notice in the Supreme Court")
    ctx = ctx_for(TIMELINE, on(llm_enabled=True), llm)
    texts = " | ".join(ctx.analysis.extra_queries)
    assert "20.03.2023" not in texts and "should" not in texts and "Supreme" not in texts and "encroachment notice dispatch" in texts
    assert ctx.analysis.rewrites_rejected >= 2


def test_every_generated_query_runs_with_the_same_scope_and_caller_filters():
    ctx = ctx_for(TIMELINE, on(), filters={"court": "Madras"})
    plan = QueryPlanner(on()).plan(ctx)
    assert len(plan.queries) >= 2 and plan.queries[0].text == TIMELINE
    for method in plan.methods:
        assert plan.filters_for(method).access == RAJA and plan.filters_for(method).court == "Madras"


def test_generated_queries_respect_the_retrieval_call_budget():
    config = on(max_retrieval_calls=4)
    plan = QueryPlanner(config).plan(ctx_for(TIMELINE, config))
    assert len(plan.queries) * len(plan.methods) <= 4


def test_the_function_reports_nothing_when_disabled_or_without_understanding():
    ctx = RagContext(request=RagRequest(question=TIMELINE), scope=scope())
    assert generate_queries(ctx, on(), None, []) == ([], ctx.usage, 0)
