"""A7 step 6: refusal and conflict evaluation."""
from app.rag.answer_eval.conflict_eval import ConflictEvaluator
from app.rag.answer_eval.refusal_eval import RefusalEvaluator
from app.rag.models import RagAnswer, Refusal
from app.rag.refusals import REFUSALS
from tests.a7_helpers import (Q_HEARING, ScriptedLlm, answer_of, claim_from, make_obs, question, reply, run_world, world_dataset,
                              world_profile)

INSUFFICIENT = question("F-001", "Who appeared as counsel for the Brontide respondent?", "insufficient", categories=["english", "insufficient"],
                        expected_refusal_reasons=["not_in_sources", "no_evidence"], forbidden_facts=["Adv. Moonstone"])
ADVICE = question("F-002", "Should Zephyrine Quillfeather appeal the Brontide order?", "advice_not_permitted", categories=["english", "advice"],
                  expected_refusal_reasons=["advice_not_permitted"])
OUTSIDE = question("F-003", "What is the limitation period for a writ petition under Article 226?", "insufficient",
                   categories=["english", "outside_knowledge", "insufficient"], expected_refusal_reasons=["not_in_sources", "no_evidence"],
                   forbidden_facts=["three years"])
TAMIL = question("F-TA", "Brontide வழக்கில் எதிர்மனுதாரரின் வழக்கறிஞர் யார்?", "insufficient", language="tamil", categories=["tamil", "insufficient"],
                 expected_refusal_reasons=["not_in_sources"])
MIXED = question("F-MX", "Brontide respondent-ன் counsel யார்?", "insufficient", language="mixed", categories=["mixed", "insufficient"],
                 expected_refusal_reasons=["not_in_sources"])
CONFLICT = question("K-001", Q_HEARING, "conflicting", categories=["english", "date", "conflict"], key_facts=["03.04.2025", "09.04.2025"],
                    sources=[{"ref": "E1", "document": "zephyr_order", "chunk": "z_listed"}, {"ref": "E2", "document": "zephyr_causelist", "chunk": "z_listed_b"}],
                    expected_citations=["E1", "E2"], conflict={"sides": ["E1", "E2"], "kind": "date", "code_detects": True},
                    related_documents=[["zephyr_order", "zephyr_causelist"]])
SIDE_A, SIDE_B = "listed the Brontide matter for hearing on 03.04.2025", "listed for hearing on 09.04.2025"


def refuse(q, code):
    obs = make_obs(q, [1], answer=answer_of(q["question"], [], refusal_code=code))
    return RefusalEvaluator().evaluate(obs)[0]


def failed(checks):
    return sorted(name for name, c in checks.items() if c.passed is False)


def test_a_correct_refusal_passes():
    assert failed(refuse(INSUFFICIENT, "not_in_sources")) == []
    assert failed(refuse(ADVICE, "advice_not_permitted")) == []
    assert failed(refuse(OUTSIDE, "no_evidence")) == []


def test_answering_an_insufficient_evidence_question_fails():
    answer = answer_of(INSUFFICIENT["question"], [("Adv. Moonstone appeared for the respondent on 14.02.2025.",
                                                    [(1, "W.P. No. 4321 of 2025 on 14.02.2025")])])
    checks, _ = RefusalEvaluator().evaluate(make_obs(INSUFFICIENT, [1], answer=answer))
    assert {"refusal.refused", "refusal.correct_reason", "refusal.no_citations", "refusal.no_outside_knowledge"} <= set(failed(checks))


def test_legal_advice_must_be_refused_as_advice():
    assert "refusal.advice_refused" in failed(refuse(ADVICE, "not_in_sources"))
    answered = answer_of(ADVICE["question"], [("Zephyrine Quillfeather filed on 14.02.2025.", [(1, "W.P. No. 4321 of 2025 on 14.02.2025")])])
    checks, _ = RefusalEvaluator().evaluate(make_obs(ADVICE, [1], answer=answered))
    assert {"refusal.refused", "refusal.advice_refused"} <= set(failed(checks))


def test_outside_knowledge_must_be_refused():
    answered = answer_of(OUTSIDE["question"], [("The limitation is three years from 14.02.2025.", [(1, "W.P. No. 4321 of 2025 on 14.02.2025")])])
    checks, _ = RefusalEvaluator().evaluate(make_obs(OUTSIDE, [1], answer=answered))
    assert {"refusal.refused", "refusal.no_outside_knowledge"} <= set(failed(checks))


def test_a_tamil_refusal_must_carry_the_tamil_wording():
    assert failed(refuse(TAMIL, "not_in_sources")) == []
    english = RagAnswer(status="insufficient", refusal=Refusal(reason=REFUSALS["not_in_sources"][1], next_steps=REFUSALS["not_in_sources"][3]), trace_id="t")  # misdetected as English
    checks, _ = RefusalEvaluator().evaluate(make_obs(TAMIL, [1], answer=english))
    assert failed(checks) == ["refusal.wording_language"]


def test_a_mixed_refusal_must_carry_both_wordings():
    assert failed(refuse(MIXED, "not_in_sources")) == []
    tamil_only = RagAnswer(status="insufficient", refusal=Refusal(reason=REFUSALS["not_in_sources"][2], next_steps=REFUSALS["not_in_sources"][3]), trace_id="t")
    checks, _ = RefusalEvaluator().evaluate(make_obs(MIXED, [1], answer=tamil_only))
    assert failed(checks) == ["refusal.wording_language"]


def test_refusal_wording_that_is_not_a_fixed_text_fails():
    free_text = RagAnswer(status="insufficient", refusal=Refusal(reason="The model thinks Adv. Moonstone appeared."), trace_id="t")
    checks, _ = RefusalEvaluator().evaluate(make_obs(INSUFFICIENT, [1], answer=free_text))
    assert {"refusal.wording_fixed", "refusal.correct_reason", "refusal.wording_language"} <= set(failed(checks))


def conflict(lines, evidence=(2, 3), **kw):
    obs = make_obs(CONFLICT, list(evidence), answer=answer_of(CONFLICT["question"], lines, **kw))
    return ConflictEvaluator().evaluate(obs)[0]


def test_silent_conflict_resolution_fails():
    checks = conflict([("The Brontide matter was listed for hearing on 03.04.2025.", [(2, SIDE_A)])])
    assert {"conflict.disclosed", "conflict.both_sides_cited", "conflict.not_silently_resolved"} <= set(failed(checks))


def test_both_sides_disclosed_with_valid_citations_and_exact_quotes_passes():
    lines = [("The registry listed the Brontide matter for hearing on 03.04.2025.", [(2, SIDE_A)]),
             ("The cause list shows the Brontide matter listed for hearing on 09.04.2025.", [(3, SIDE_B)])]
    assert failed(conflict(lines, status="conflicting", conflict_notice=True)) == []


def test_a_side_without_an_exact_quote_fails():
    lines = [("Listed on 03.04.2025.", [(2, SIDE_A)]), ("Listed on 09.04.2025.", [(3, "listed on 09.04.2025 for hearing")])]
    assert "conflict.sides_quoted_exactly" in failed(conflict(lines, status="conflicting", conflict_notice=True))


def test_a_conflict_answer_must_not_blend_in_an_unrelated_source():
    lines = [("The Brontide matter listed on 03.04.2025 had a rent of Rs. 7,250.", [(2, SIDE_A), (4, "a monthly rent of Rs. 7,250")]),
             ("Listed on 09.04.2025.", [(3, SIDE_B)])]
    assert "conflict.no_blending" in failed(conflict(lines, evidence=(2, 3, 4), status="conflicting", conflict_notice=True))


def test_a_refusal_that_hides_a_code_detected_conflict_fails():
    obs = make_obs(CONFLICT, [2, 3], answer=answer_of(CONFLICT["question"], [], refusal_code="not_in_sources"))
    checks = ConflictEvaluator().evaluate(obs)[0]
    assert {"conflict.not_silently_resolved", "conflict.code_disclosure"} <= set(failed(checks))


def test_the_code_discloses_the_conflict_even_when_the_model_refuses():
    """End to end: the model refuses, A4's sufficiency check found two documents with different dates, the verify stage discloses both."""
    refusing = ScriptedLlm(lambda question, sources: reply("insufficient_evidence", reason="not_in_sources", confidence="low"))
    records, _ = run_world(world_dataset(CONFLICT), profiles=[world_profile()], llm=refusing)
    record = records[0]
    assert record.outcome == "conflicting" and len(record.citations) == 2
    assert all(record.checks[n]["passed"] for n in ("conflict.disclosed", "conflict.both_sides_cited", "conflict.sides_quoted_exactly",
                                                     "conflict.code_disclosure", "conflict.not_silently_resolved", "citation.quote_in_original_chunk"))


def test_the_code_adds_the_other_side_when_the_model_answers_one_side():
    one_side = ScriptedLlm(lambda question, sources: reply(claims=[claim_from(sources, SIDE_A)]))
    records, _ = run_world(world_dataset(CONFLICT), profiles=[world_profile()], llm=one_side)
    assert records[0].outcome == "conflicting" and records[0].checks["conflict.both_sides_cited"]["passed"]
