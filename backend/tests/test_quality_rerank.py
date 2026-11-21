"""A5 step 5: the reranker stage. Off by default; reorders only; timeout, errors, invalid scores and an open breaker fall back to the prior
order; conflicts stay pinned; chunk identity unchanged; scope and live checks unaffected."""
import math
import os
import time

import pytest

from app.rag.models import RagContext, RagRequest
from app.rag.quality.rerank import CrossEncoderReranker, HeuristicReranker, reranker_for
from app.rag.quality.rerank_stage import RerankStage, reorder, valid_scores
from app.rag.quality.settings import QualitySettings
from app.rag.query.models import SufficiencyResult
from app.rag.retrieval.resilience import BreakerRegistry
from tests.rag_answer_helpers import FakeLlm, Visibility, ask, candidate, claim, model_json, scope, service, settings

QUESTION = "When was the encroachment notice sent to the respondent?"
RELEVANT = "The encroachment notice was sent to the respondent on 12.03.2023 by registered post."
OTHER = "The sale deed for survey 81 was registered on 12.04.2022."
CHUNKS = (candidate(1, OTHER, document_id=1, version_id=10), candidate(2, "The vakalat was signed.", document_id=2, version_id=20),
          candidate(3, RELEVANT, document_id=3, version_id=30))


class Fixed:
    name = "fixed"

    def __init__(self, scores=None, error=None, delay=0.0):
        self.values, self.error, self.delay, self.calls = scores, error, delay, 0

    def scores(self, question, texts):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.values if self.values is not None else [float(i) for i in range(len(texts))]


def on(**quality):
    return settings(rerank_enabled=True, quality=QualitySettings(**quality))


def run(reranker, config=None, candidates=CHUNKS, sufficiency=None):
    config = config or on()
    stage = RerankStage(config, BreakerRegistry(config), reranker)
    ctx = RagContext(request=RagRequest(question=QUESTION), scope=scope(), candidates=tuple(candidates), sufficiency=sufficiency)
    return stage, stage.run(ctx)


def ids(ctx):
    return [c.chunk_id for c in ctx.candidates]


def test_the_reranker_is_off_by_default():
    from app.rag.settings import RagSettings
    assert RagSettings().rerank_enabled is False and not RerankStage(settings(), BreakerRegistry(settings()), Fixed()).enabled(settings())


def test_it_reorders_by_score_and_keeps_every_chunk_unchanged():
    _, ctx = run(Fixed([0.1, 0.5, 0.9]))
    assert ids(ctx) == [3, 2, 1] and not ctx.degraded
    moved = next(c for c in ctx.candidates if c.chunk_id == 3)
    assert moved.model_dump(exclude={"adjusted_score"}) == CHUNKS[2].model_dump(exclude={"adjusted_score"})  # id, version, pages, text untouched


def test_only_the_top_n_are_reranked_and_the_rest_keep_their_place():
    _, ctx = run(Fixed([0.1, 0.9]), config=on(rerank_top_n=2))
    assert ids(ctx) == [2, 1, 3]


@pytest.mark.parametrize("reranker, code", [(Fixed(error=RuntimeError("boom")), "RuntimeError"), (Fixed([1.0]), "invalid_scores"),
                                            (Fixed([1.0, math.nan, 0.2]), "invalid_scores"), (Fixed([1.0, "x", 0.2]), "invalid_scores")])
def test_errors_and_invalid_scores_fall_back_to_the_prior_order_and_mark_the_answer_degraded(reranker, code):
    stage, ctx = run(reranker)
    assert ids(ctx) == [1, 2, 3] and ctx.degraded and f"rerank:{code}" in ctx.degraded_reasons
    assert stage.describe(ctx).endswith(f"fallback={code}")


def test_a_slow_reranker_times_out_and_the_prior_order_stands():
    started = time.monotonic()
    _, ctx = run(Fixed([0.1, 0.5, 0.9], delay=1.0), config=on(rerank_timeout_ms=100))
    assert ids(ctx) == [1, 2, 3] and "rerank:timeout" in ctx.degraded_reasons and time.monotonic() - started < 0.9
    time.sleep(1.0)  # let the abandoned call finish before the next test uses the worker


def test_repeated_failures_open_the_breaker_and_the_reranker_is_no_longer_called():
    config = on()
    breakers, failing = BreakerRegistry(config.model_copy(update={"breaker_failures": 2})), Fixed(error=RuntimeError("x"))
    stage = RerankStage(config, breakers, failing)
    ctx = RagContext(request=RagRequest(question=QUESTION), scope=scope(), candidates=CHUNKS)
    for _ in range(3):
        out = stage.run(ctx)
    assert failing.calls == 2 and "rerank:circuit_open" in out.degraded_reasons and ids(out) == [1, 2, 3]


def test_conflicting_chunks_stay_pinned_in_front_whatever_the_scores():
    conflict = SufficiencyResult(decision="conflicting", reason="material_fact_conflict", conflicting_chunk_ids=(1, 2))
    _, ctx = run(Fixed([0.0, 0.0, 9.9]), sufficiency=conflict)
    assert ids(ctx)[:2] == [1, 2]


def test_the_reorder_is_always_a_permutation_and_validation_catches_bad_input():
    out = reorder(CHUNKS, [3.0, 1.0, 2.0], ())
    assert sorted(c.chunk_id for c in out) == [1, 2, 3] and [c.chunk_id for c in out] == [1, 3, 2]
    assert valid_scores([1, 2.5], 2) and not valid_scores(None, 0) and not valid_scores([math.inf, 1], 2) and not valid_scores([1], 2)


def test_a_reranked_but_unauthorised_chunk_is_still_refused_at_the_citation_check():
    llm = FakeLlm(model_json([claim("The notice was sent on 12.03.2023.", ["S1"], "notice was sent to the respondent on 12.03.2023")]))
    result = ask(service(CHUNKS, llm, config=on(rerank_model="heuristic"), visibility=Visibility(hidden={3})), QUESTION)
    assert result.answer is None and result.citations == []


def test_with_the_reranker_on_the_best_evidence_reaches_a_tight_budget():
    svc = service(CHUNKS, FakeLlm(model_json()), config=on(rerank_model="heuristic").model_copy(update={"evidence_max_chunks": 1, "min_evidence_chunks": 1}))
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    assert [i.chunk_id for i in ctx.evidence.items] == [3]
    plain = service(CHUNKS, FakeLlm(model_json()), config=settings().model_copy(update={"evidence_max_chunks": 1, "min_evidence_chunks": 1}))
    assert [i.chunk_id for i in plain.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope())).evidence.items] == [1]


def test_the_heuristic_reranker_scores_question_overlap():
    scores = HeuristicReranker().scores(QUESTION, [OTHER, RELEVANT])
    assert scores[1] > scores[0] and isinstance(reranker_for("heuristic"), HeuristicReranker)


MMARCO = "/models/mmarco-mMiniLMv2-L12-H384-v1"


@pytest.mark.skipif(not os.path.isdir(MMARCO), reason="the local mmarco reranker is not mounted")
def test_the_local_cross_encoder_loads_offline_and_prefers_the_relevant_chunk():
    reranker = CrossEncoderReranker(MMARCO)
    scores = reranker.scores(QUESTION, [OTHER, RELEVANT])
    assert len(scores) == 2 and scores[1] > scores[0] and reranker.name == "cross-encoder:mmarco-mMiniLMv2-L12-H384-v1"
