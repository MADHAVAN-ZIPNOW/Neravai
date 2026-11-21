"""A4 step 7: decomposition, off by default; simple questions never split; each sub-question runs the full verified pipeline under the same
scope; only verified claims reach the combined answer."""
import json

from app.rag.metrics import RagMetrics
from app.rag.models import Citation, RagAnswer, RagContext, RagRequest
from app.rag.query.decompose import combine, sub_questions
from app.rag.query.llm import QueryModel
from app.rag.query.settings import QuerySettings
from app.rag.service import RagService
from app.search.access import AccessScope
from tests.rag_answer_helpers import (FakeLlm, FakeOrchestrator, Visibility, WordCounter, candidate, claim, fake_fuse, model_json, quote_from_prompt,
                                      scope, settings)

RAJA = AccessScope(folders=("clients/raja",))
COMPOUND = "Compare the petitioner's claim and the respondent's reply about the encroachment notice"
CLAIM = "The petitioner claims the encroachment notice was ignored by the respondent."
REPLY = "The respondent replied that the encroachment notice was never received."
SOURCES = (candidate(1, CLAIM, document_id=1), candidate(2, REPLY, document_id=2))


def on(**query):
    return settings(query=QuerySettings(decomposition_enabled=True, **query))


def ctx_for(question):
    return RagContext(request=RagRequest(question=question), scope=scope(access=RAJA))


def quoting(messages, schema):
    """A model that quotes the start of the first source it is given."""
    quote = quote_from_prompt(messages, "S1", 6)
    return model_json([claim(quote, ["S1"], quote)])


def svc(config, llm, visibility=None, orchestrator=None):
    return RagService(config, counter=WordCounter(), llm=llm, orchestrator=orchestrator or FakeOrchestrator(), fuse=fake_fuse(SOURCES),
                      visibility=visibility or Visibility(), metrics=RagMetrics())


def test_decomposition_is_off_by_default():
    assert QuerySettings().decomposition_enabled is False
    assert sub_questions(ctx_for(COMPOUND), settings(), None)[0] == []


def test_simple_questions_are_never_decomposed():
    for question in ("When was the encroachment notice sent?", "What relief does the petitioner seek?"):
        assert sub_questions(ctx_for(question), on(), None)[0] == []


def test_a_compound_question_is_split_into_sub_questions_from_its_own_words():
    subs, _ = sub_questions(ctx_for(COMPOUND), on(), None)
    assert subs == ["the petitioner's claim about the encroachment notice", "the respondent's reply about the encroachment notice"]


def test_the_number_of_sub_questions_is_capped():
    question = "Compare the claim, the reply, the order and the rejoinder about the notice"
    assert len(sub_questions(ctx_for(question), on(decomposition_max=2), None)[0]) == 2


def test_model_proposed_sub_questions_are_checked_and_only_used_for_compound_questions():
    llm = FakeLlm(json.dumps({"status": "ok", "queries": ["petitioner claim on the notice", "notice dated 20.03.2023 in the Supreme Court"]}))
    config = on(llm_enabled=True)
    model = QueryModel(config, llm, WordCounter())
    subs, _ = sub_questions(ctx_for("Compare what both sides said about the encroachment notice"), config, model)
    assert subs == []  # one proposal was unsafe (an invented date and court), so fewer than two remain: the question is answered whole
    assert sub_questions(ctx_for("When was the notice sent?"), config, model)[0] == [] and len(llm.calls) == 1


def test_each_sub_question_runs_the_full_pipeline_under_the_same_scope_and_filters():
    orchestrator, visibility = FakeOrchestrator(), Visibility()
    service = svc(on(), FakeLlm(responder=quoting), visibility, orchestrator)
    result = service.answer(RagRequest(question=COMPOUND, filters={"court": "Madras"}), scope(access=RAJA))
    assert orchestrator.calls == 2 and len(visibility.calls) == 2 and all(call[1] == RAJA for call in visibility.calls)
    assert result.status == "answered" and result.answer.startswith("1. the petitioner's claim about the encroachment notice")
    assert result.verdict.reasons == ("decomposed",)


def test_sub_answers_are_citation_validated_and_invalid_citations_removed():
    service = svc(on(), FakeLlm(responder=quoting), visibility=Visibility(hidden={1}))
    result = service.answer(RagRequest(question=COMPOUND), scope(access=RAJA))
    assert 1 not in {c.chunk_id for c in result.citations}  # the hidden chunk can never be cited by any sub-answer


def test_an_unsupported_sub_claim_never_reaches_the_combined_answer():
    invented = FakeLlm(model_json([claim("The court awarded costs of Rs. 9,999.", ["S1"], "the court awarded costs to the petitioner")]))
    result = svc(on(), invented).answer(RagRequest(question=COMPOUND), scope(access=RAJA))
    assert result.answer is None and result.status in ("insufficient", "unavailable") and "9,999" not in json.dumps(result.model_dump())


def answer(text, markers_to_chunks, status="answered", confidence="medium", partial=False):
    citations = [Citation(marker=m, chunk_id=c, document_id=c, page_start=1, page_end=1, quotes=[f"quote {c}"]) for m, c in markers_to_chunks]
    return RagAnswer(answer=text, status=status, confidence=confidence, partial=partial, citations=citations, trace_id="sub")


def test_combining_renumbers_markers_and_merges_citations_of_the_same_chunk():
    first = answer("Claim one. [1][2]", [(1, 10), (2, 20)])
    second = answer("Claim two. [1]", [(1, 20)])
    result = combine("parent", ["sub one", "sub two"], [first, second])
    assert result.answer == "1. sub one\nClaim one. [1][2]\n2. sub two\nClaim two. [2]" and result.trace_id == "parent"
    assert [(c.marker, c.chunk_id) for c in result.citations] == [(1, 10), (2, 20)] and result.confidence == "medium"


def test_a_refused_sub_question_makes_the_answer_partial_and_low_confidence_with_fixed_refusal_text():
    from app.rag.models import Refusal
    refused = RagAnswer(status="insufficient", refusal=Refusal(reason="The retrieved documents do not answer this question."), trace_id="s")
    result = combine("parent", ["sub one", "sub two"], [answer("Claim one. [1]", [(1, 10)]), refused])
    assert result.partial and result.confidence == "low" and "The retrieved documents do not answer this question." in result.answer


def test_if_no_sub_question_is_answered_the_most_serious_refusal_stands():
    from app.rag.models import Refusal
    refused = RagAnswer(status="insufficient", refusal=Refusal(reason="x"), trace_id="a")
    down = RagAnswer(status="unavailable", refusal=Refusal(reason="y"), trace_id="b")
    result = combine("parent", ["a", "b"], [refused, down])
    assert result.status == "unavailable" and result.answer is None and result.trace_id == "parent"
