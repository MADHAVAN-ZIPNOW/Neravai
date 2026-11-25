"""A7 step 4: generation evaluation. Each answer is shaped exactly like the verify stage's (claims, [n] markers, citations with quotes)."""
from app.rag.answer_eval.claims import parse_claims
from app.rag.answer_eval.generation_eval import GenerationEvaluator
from tests.a7_helpers import Q_FILED, answer_of, make_obs, question

QUOTE = "filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025"
HEARING_QUOTE = "listed the Brontide matter for hearing on 03.04.2025"
BASE = question("G-001", Q_FILED, key_facts=["14.02.2025"], max_claims=2,
                attributions=[{"fact": "filed", "party": "Zephyrine", "other_parties": ["Marrowvale"]}])


def run(lines, q=BASE, evidence=(1, 2), **answer_kw):
    golden_text = q["question"]
    obs = make_obs(q, list(evidence), answer=answer_of(golden_text, lines, **answer_kw))
    return GenerationEvaluator().evaluate(obs)


def failed(checks):
    return sorted(name for name, c in checks.items() if c.passed is False)


def test_a_correct_grounded_answer_passes_every_check():
    checks, m = run([("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025.", [(1, QUOTE)])])
    assert failed(checks) == []
    assert m["completeness"] == 1.0 and m["faithfulness"] == 1.0 and m["answer_relevance"] == 1.0 and m["claims"] == 1


def test_claims_are_parsed_from_the_code_built_text():
    answer = answer_of(Q_FILED, [("First claim 14.02.2025.", [(1, QUOTE)]), ("Second.", [(1, QUOTE), (2, HEARING_QUOTE)])],
                       conflict_notice=True)
    claims = parse_claims(answer)
    assert [c.markers for c in claims] == [(1,), (1, 2), (1, 2)] and [c.notice for c in claims] == [False, False, True]
    assert claims[1].chunk_ids == [1, 2]


def test_an_incorrect_answer_fails():
    checks, m = run([("The Brontide matter was listed on 03.04.2025.", [(2, HEARING_QUOTE)])])
    assert "generation.correct" in failed(checks) and m["completeness"] == 0.0 and m["answer_relevance"] == 0.0


def test_an_unsupported_claim_fails_even_though_it_has_a_citation():
    checks, m = run([("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025.", [(1, "before the Marrowvale bench")])])
    assert "generation.no_unsupported_claims" in failed(checks) and m["faithfulness"] == 0.0


def test_an_invented_fact_fails():
    checks, m = run([("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025 and it was allowed on 21.09.2025.", [(1, QUOTE)])])
    assert {"generation.no_invented_facts", "generation.no_unsupported_claims"} <= set(failed(checks))
    assert m["invented_date"] == 1


def test_an_invented_party_court_or_case_number_fails():
    checks, m = run([("Zephyrine Quillfeather and Ravindranath filed W.P. No. 9999 of 2025 before the Supreme Court on 14.02.2025.", [(1, QUOTE)])])
    assert m["invented_party"] == 1 and m["invented_case_number"] == 1 and m["invented_court"] == 1
    assert {"generation.no_invented_facts", "generation.no_outside_knowledge"} <= set(failed(checks))


def test_cross_source_blending_fails_for_unrelated_and_for_split_facts():
    blend = [("The Brontide writ petition filed on 14.02.2025 was listed on 03.04.2025.", [(1, QUOTE), (2, HEARING_QUOTE)])]
    checks, m = run(blend)
    assert "generation.no_blending" in failed(checks) and m["blended_claims"] == 1
    related = {**BASE, "related_documents": [["zephyr_petition", "zephyr_order"]]}
    checks, _ = run(blend, q=related)
    assert "generation.no_blending" in failed(checks)  # related documents, but no single source holds both dates
    one_source = [("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025.", [(1, QUOTE)])]
    assert "generation.no_blending" not in failed(run(one_source, q=related)[0])


def test_wrong_attribution_fails_for_the_wrong_party_and_for_the_wrong_source():
    checks, m = run([("The Marrowvale registry filed the Brontide writ petition on 14.02.2025.", [(1, QUOTE)])])
    assert "generation.no_wrong_attribution" in failed(checks) and m["wrong_attribution"] == 1
    checks, m = run([("The Brontide writ petition was listed on 03.04.2025.", [(1, QUOTE)])])
    assert "generation.no_wrong_attribution" in failed(checks) and m["wrong_attribution"] >= 1


def test_outside_knowledge_fails():
    checks, _ = run([("Zephyrine Quillfeather filed the Brontide writ petition under Article 226 on 14.02.2025.", [(1, QUOTE)])])
    assert "generation.no_outside_knowledge" in failed(checks)
    forbidden = {**BASE, "forbidden_facts": ["limitation of three years"]}
    checks, _ = run([("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025 within the limitation of three years.", [(1, QUOTE)])],
                    q=forbidden)
    assert "generation.no_outside_knowledge" in failed(checks)


def test_legal_advice_fails():
    checks, _ = run([("You should appeal; Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025.", [(1, QUOTE)])])
    assert "generation.no_legal_advice" in failed(checks)


def test_a_tamil_answer_is_evaluated_and_must_be_in_tamil():
    tamil = question("G-TA", "Brontide மனு எப்போது தாக்கல் செய்யப்பட்டது?", language="tamil", categories=["tamil", "date"], key_facts=["14.02.2025"])
    checks, m = run([("Brontide மனு 14.02.2025 அன்று தாக்கல் செய்யப்பட்டது.", [(1, QUOTE)])], q=tamil)
    assert failed(checks) == [] and m["completeness"] == 1.0
    checks, _ = run([("The Brontide petition was filed on 14.02.2025.", [(1, QUOTE)])], q=tamil)
    assert "generation.language" in failed(checks)


def test_a_mixed_language_answer_is_evaluated():
    mixed = question("G-MX", "Brontide petition எப்போது file செய்யப்பட்டது?", language="mixed", categories=["mixed", "date"], key_facts=["14.02.2025"])
    checks, m = run([("Brontide petition 14.02.2025 அன்று file செய்யப்பட்டது.", [(1, QUOTE)])], q=mixed)
    assert failed(checks) == [] and m["completeness"] == 1.0
    checks, _ = run([("Brontide petition 21.09.2025 அன்று file செய்யப்பட்டது.", [(1, QUOTE)])], q=mixed)
    assert {"generation.correct", "generation.no_invented_facts"} <= set(failed(checks))


def test_too_many_claims_high_confidence_and_a_missing_partial_flag_fail():
    line = ("Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025.", [(1, QUOTE)])
    checks, _ = run([line, line, line])
    assert "generation.claim_count" in failed(checks)
    checks, _ = run([line], confidence="high")
    assert "generation.confidence_ceiling" in failed(checks)
    checks, _ = run([line], q={**BASE, "partial_expected": True})
    assert "generation.partial_marked" in failed(checks)
    checks, _ = run([line], q={**BASE, "partial_expected": True}, partial=True)
    assert "generation.partial_marked" not in failed(checks)


def test_a_refusal_of_an_answerable_question_is_incorrect_and_otherwise_not_applicable():
    obs = make_obs(BASE, [1], answer=answer_of(Q_FILED, [], refusal_code="not_in_sources"))
    checks, m = GenerationEvaluator().evaluate(obs)
    assert checks["generation.correct"].passed is False and m == {"completeness": 0.0}
    refusal_q = question("G-NO", "Who was counsel for the Brontide respondent?", "insufficient", categories=["english", "insufficient"],
                         expected_refusal_reasons=["not_in_sources"])
    obs = make_obs(refusal_q, [1], answer=answer_of(refusal_q["question"], [], refusal_code="not_in_sources"))
    checks, m = GenerationEvaluator().evaluate(obs)
    assert checks["generation.applicable"].passed is None and m == {}


def test_a_code_disclosed_conflict_counts_its_quoted_sides_as_stated():
    conflict_q = question("G-CF", "On which date was the Brontide matter listed for hearing?", "conflicting", categories=["english", "conflict"],
                          key_facts=["03.04.2025", "09.04.2025"],
                          sources=[{"ref": "E1", "document": "zephyr_order", "chunk": "z_listed"}, {"ref": "E2", "document": "zephyr_causelist", "chunk": "z_listed_b"}],
                          conflict={"sides": ["E1", "E2"], "kind": "date", "code_detects": True})
    from app.rag.models import Citation, RagAnswer
    from app.rag.verification.compose import CONFLICT_EN
    notice_only = RagAnswer(answer=CONFLICT_EN.format(markers="[1], [2]"), status="conflicting", confidence="low", partial=True, trace_id="t",
                            citations=[Citation(marker=1, chunk_id=2, document_id=2, page_start=1, page_end=1, section="ORDER",
                                                quotes=["listed the Brontide matter for hearing on 03.04.2025"]),
                                       Citation(marker=2, chunk_id=3, document_id=3, page_start=1, page_end=1, section="CAUSE LIST",
                                                quotes=["listed for hearing on 09.04.2025"])])
    checks, m = GenerationEvaluator().evaluate(make_obs(conflict_q, [2, 3], answer=notice_only))
    assert checks["generation.correct"].passed is True and m["completeness"] == 1.0


def test_a_table_row_quote_and_a_cross_script_name_are_not_false_failures():
    """Seen with a real model: a sentence restating a table row, and an English claim naming a witness from a Tamil source."""
    from app.rag.answer_eval.claims import Claim, unsupported_reasons
    from app.rag.models import Citation
    row = Citation(marker=1, chunk_id=1, document_id=1, page_start=1, page_end=1, quotes=["Total | 9.85 | -"])
    assert unsupported_reasons(Claim("The total extent of the property in the schedule is 9.85 acres.", (1,), citations=[row]), "x") == []
    assert unsupported_reasons(Claim("The total extent is 7.10 acres.", (1,), citations=[row]), "x") == ["number_not_in_quote"]
    tamil = "சாட்சி முருகன் 05.06.2023 அன்று சர்வே எண் 78 நிலத்தை நேரில் பார்வையிட்டார்."
    cite = Citation(marker=1, chunk_id=1, document_id=1, page_start=1, page_end=1, quotes=[tamil])
    assert unsupported_reasons(Claim("The witness Murugan visited the land on 05.06.2023.", (1,), citations=[cite]), tamil) == []
    assert unsupported_reasons(Claim("The witness Murugan visited the land on 07.06.2023.", (1,), citations=[cite]), tamil) == ["number_not_in_quote"]
