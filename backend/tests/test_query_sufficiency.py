"""A4 step 4: evidence sufficiency, decided in code before the model is called."""
import json

import pytest

from app.rag.query.sufficiency import assess
from app.rag.query.understanding import understand
from tests.rag_answer_helpers import FakeLlm, Visibility, ask, candidate, claim, model_json, service, settings

NOTICE_A = "The encroachment notice was sent to the respondent on 12.03.2023 by registered post."
NOTICE_B = "The encroachment notice was sent to the respondent on 20.03.2023 according to the postal receipt."
FEE = "The petitioner paid the court fee of Rs. 4,500 for the writ petition."
FEE_B = "The court fee paid for the writ petition was Rs. 5,000."
TAMIL = "எதிர்மனுதாரருக்கு ஆக்கிரமிப்பு அறிவிப்பு அனுப்பப்பட்டது."
UNRELATED = "The marriage was solemnised at the temple in the presence of relatives."


def decide(question, *chunks, **changes):
    return assess(question, understand(question), list(chunks), settings(**changes))


def test_no_evidence_is_insufficient():
    result = decide("When was the encroachment notice sent?")
    assert (result.decision, result.reason) == ("insufficient", "no_evidence")


def test_unrelated_evidence_is_insufficient():
    result = decide("When was the encroachment notice sent?", candidate(1, UNRELATED), candidate(2, "The vakalat was signed by the advocate."))
    assert (result.decision, result.reason, result.relevant_chunks) == ("insufficient", "not_relevant", 0)


def test_evidence_that_shares_the_questions_words_is_sufficient():
    result = decide("When was the encroachment notice sent to the respondent?", candidate(1, NOTICE_A), candidate(2, UNRELATED))
    assert (result.decision, result.relevant_chunks, result.candidates) == ("sufficient", 1, 2)


def test_a_chunk_in_another_language_counts_only_through_dense_similarity():
    question = "When was the encroachment notice sent?"
    assert decide(question, candidate(1, TAMIL)).decision == "insufficient"  # no shared words, no dense score
    close = candidate(1, TAMIL).model_copy(update={"dense_score": 0.86})
    far = candidate(1, TAMIL).model_copy(update={"dense_score": 0.62})
    assert decide(question, close).decision == "sufficient" and decide(question, far).decision == "insufficient"


def test_identifiers_the_user_named_must_be_in_the_evidence():
    found = decide("What happened in W.P. No. 1234 of 2024 about the court fee?", candidate(1, "W.P. No. 1234 of 2024: " + FEE))
    assert found.decision == "sufficient"
    missing = decide("What happened in W.P. No. 9999 of 2024 about the court fee?", candidate(1, FEE))
    assert (missing.decision, missing.reason, missing.missing_identifiers) == ("needs_refinement", "identifiers_not_found", 1)


def test_evidence_covering_only_part_of_what_was_named_needs_refinement():
    result = decide("Was the notice dated 12.03.2023 about W.P. No. 77 of 2021?", candidate(1, NOTICE_A))
    assert (result.decision, result.reason, result.missing_identifiers) == ("needs_refinement", "partial_identifiers", 1)


def test_two_documents_giving_different_dates_for_the_event_are_conflicting():
    result = decide("When was the encroachment notice sent?", candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=2))
    assert (result.decision, result.reason, result.conflicting_chunk_ids) == ("conflicting", "material_fact_conflict", (1, 2))
    assert result.conflict_quotes == {1: NOTICE_A, 2: NOTICE_B}


def test_two_amounts_for_the_same_fee_in_two_documents_are_conflicting():
    result = decide("How much court fee was paid for the writ petition?", candidate(1, FEE, document_id=1), candidate(2, FEE_B, document_id=2))
    assert result.decision == "conflicting"


def test_different_dates_in_one_document_or_in_unrelated_sentences_are_not_a_conflict():
    same_doc = decide("When was the encroachment notice sent?", candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=1))
    assert same_doc.decision == "sufficient"
    other = candidate(2, "The marriage was registered on 05.06.2001.", document_id=2)
    assert decide("When was the encroachment notice sent?", candidate(1, NOTICE_A), other).decision == "sufficient"
    assert decide("What does the notice say?", candidate(1, NOTICE_A), candidate(2, NOTICE_B, document_id=2)).decision == "sufficient"  # not a date question


def test_the_thresholds_come_from_settings():
    question = "When was the encroachment notice sent to the respondent by post?"
    weak = candidate(1, "notice sent")
    assert decide(question, weak).decision == "insufficient"
    assert decide(question, weak, min_term_coverage=0.2).decision == "sufficient"


# ---- in the pipeline ----

QUESTION = "When was the encroachment notice sent to the respondent?"


def test_insufficient_evidence_is_refused_before_the_model_is_called_whatever_its_confidence():
    llm = FakeLlm(model_json([claim("x", ["S1"], "The marriage was solemnised")], confidence="high"))
    result = ask(service((candidate(1, UNRELATED),), llm), QUESTION)
    assert result.status == "insufficient" and result.answer is None and llm.calls == []
    assert result.verdict.reasons == ("not_relevant",) and "do not answer" in result.refusal.reason


def test_missing_identifiers_are_refused_with_their_own_reason():
    llm = FakeLlm(model_json())
    result = ask(service((candidate(1, FEE),), llm), "What did W.P. No. 9999 of 2024 decide on the court fee?")
    assert result.status == "insufficient" and llm.calls == [] and "case number, date or section" in result.refusal.reason


def test_sufficient_evidence_goes_on_to_the_a3_answer_path():
    llm = FakeLlm(model_json([claim("The notice was sent on 12.03.2023.", ["S1"], "notice was sent to the respondent on 12.03.2023")]))
    result = ask(service((candidate(1, NOTICE_A),), llm), QUESTION)
    assert result.status == "answered" and len(llm.calls) == 1 and result.verdict.verdict == "sufficient"


def test_a_conflict_the_model_hides_is_still_disclosed_with_both_sources_cited():
    one_sided = FakeLlm(model_json([claim("The notice was sent on 12.03.2023.", ["S1"], "notice was sent to the respondent on 12.03.2023")],
                                   confidence="high"))
    chunks = (candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=2))
    result = ask(service(chunks, one_sided), QUESTION)
    assert result.status == "conflicting" and result.confidence == "low"
    assert {c.chunk_id for c in result.citations} == {1, 2} and result.answer.splitlines()[-1].startswith("Note: the sources disagree")
    assert [q for c in result.citations for q in c.quotes if c.chunk_id == 2] == [NOTICE_B]


def test_a_conflicting_source_the_user_may_no_longer_see_is_not_cited():
    one_sided = FakeLlm(model_json([claim("The notice was sent on 12.03.2023.", ["S1"], "notice was sent to the respondent on 12.03.2023")]))
    chunks = (candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=2))
    result = ask(service(chunks, one_sided, visibility=Visibility(hidden={2})), QUESTION)
    assert {c.chunk_id for c in result.citations} == {1}


def test_conflicting_chunks_are_moved_to_the_front_so_both_reach_the_prompt():
    chunks = (candidate(5, UNRELATED, document_id=5), candidate(6, "The vakalat was signed."), candidate(1, NOTICE_A, document_id=1),
              candidate(2, NOTICE_B, document_id=2))
    llm = FakeLlm(model_json())
    ask(service(chunks, llm, config=settings(evidence_max_chunks=2, min_evidence_chunks=1)), QUESTION)
    prompt = llm.calls[0][0][1]["content"]
    assert NOTICE_A in prompt and NOTICE_B in prompt


def test_a_refused_advice_question_is_refused_as_advice_not_as_missing_evidence():
    llm = FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources"))
    result = ask(service((candidate(1, NOTICE_A),), llm), "Should the respondent reply to the encroachment notice sent to him?")
    assert result.verdict.reasons == ("advice_not_permitted",) and "legal advice" in result.refusal.reason


def test_sufficiency_can_be_switched_off_and_then_a3_behaves_as_before():
    from app.rag.query.settings import QuerySettings
    llm = FakeLlm(model_json())
    ask(service((candidate(1, UNRELATED),), llm, config=settings(query=QuerySettings(sufficiency_enabled=False))), QUESTION)
    assert len(llm.calls) == 1


def test_the_trace_names_the_decision_and_reason_only():
    from app.rag.models import RagContext, RagRequest
    from tests.rag_answer_helpers import scope
    svc = service((candidate(1, NOTICE_A),), FakeLlm(model_json()))
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    event = next(e for e in ctx.trace if e.stage == "sufficiency")
    assert event.detail == "decision=sufficient reason=relevant_evidence" and "notice" not in json.dumps(event.model_dump())


def test_when_the_model_refuses_but_the_code_found_a_conflict_the_conflict_itself_is_reported():
    chunks = (candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=2))
    result = ask(service(chunks, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources"))), QUESTION)
    assert result.status == "conflicting" and result.partial and result.confidence == "low" and result.refusal is None
    assert result.answer == "Note: the sources disagree on this point; see [1], [2]."  # a fixed notice: no model text
    assert {c.chunk_id: c.quotes for c in result.citations} == {1: [NOTICE_A], 2: [NOTICE_B]}
    assert result.verdict.reasons == ("code_detected_conflict",)


def test_a_conflict_is_not_reported_instead_of_an_advice_refusal_or_when_a_side_is_not_visible():
    chunks = (candidate(1, NOTICE_A, document_id=1), candidate(2, NOTICE_B, document_id=2))
    refusing = FakeLlm(model_json(status="insufficient_evidence", reason="advice_not_permitted"))
    assert ask(service(chunks, refusing), QUESTION).status == "insufficient"
    hidden = ask(service(chunks, FakeLlm(model_json(status="insufficient_evidence", reason="not_in_sources")), visibility=Visibility(hidden={2})), QUESTION)
    assert hidden.status == "insufficient" and hidden.answer is None


def test_conflicting_chunks_reach_the_prompt_even_when_other_chunks_score_higher_and_have_lower_ids():
    fillers = tuple(candidate(i, f"The encroachment notice file number {i} was opened.", document_id=i, version_id=i * 10, score=0.9) for i in (1, 2, 3))
    conflict = (candidate(98, NOTICE_A, document_id=98, version_id=980, score=0.2), candidate(99, NOTICE_B, document_id=99, version_id=990, score=0.1))
    llm = FakeLlm(model_json())
    ask(service(fillers + conflict, llm, config=settings(evidence_max_chunks=2, min_evidence_chunks=1)), QUESTION)
    prompt = llm.calls[0][0][1]["content"]
    assert NOTICE_A in prompt and NOTICE_B in prompt and "file number 1 was opened" not in prompt


def test_a_different_clients_document_is_not_a_conflict():
    """Seen in the preview: an admin sees every client, and another client's notice date was flagged as a conflict."""
    from app.rag.query.sufficiency import find_conflict
    from app.rag.query.understanding import understand
    from tests.rag_answer_helpers import candidate
    question = "When was the encroachment notice sent?"
    ours = candidate(1, "The petitioner sent the encroachment notice on 12.03.2023.", document_id=1)
    other = candidate(2, "Selvi sent an encroachment notice on 20.03.2023.", document_id=2)
    same_matter = candidate(3, "The encroachment notice was sent on 14.03.2023.", document_id=3)
    for c, folder in ((ours, "clients/raja/wp-1"), (other, "clients/selvi/notice"), (same_matter, "clients/raja/wp-1")):
        object.__setattr__(c, "metadata", {"folder_path": folder})
    assert find_conflict(question, understand(question), [ours, other]) == ((), {})
    chunks, _ = find_conflict(question, understand(question), [ours, other, same_matter])
    assert set(chunks) == {1, 3}
