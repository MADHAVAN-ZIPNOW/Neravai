"""A7 step 7: Tamil and mixed Tamil-English evaluation, measured separately per DATASET language through the real pipeline."""
from app.rag.answer_eval.language_eval import SEED_LABEL, scorecard
from tests.a6_helpers import FakeDb
from tests.a7_helpers import Q_FILED, ScriptedLlm, claim_from, honest, question, reply, run_world, tamil_rows, world_dataset, world_profile

TA_Q = "ப்ரோன்டைட் ரிட் மனு எப்போது தாக்கல் செய்யப்பட்டது?"
MX_Q = "Brontide writ petition எப்போது தாக்கல் செய்யப்பட்டது?"
TA_COUNSEL = "ப்ரோன்டைட் வழக்கில் எதிர்மனுதாரரின் வழக்கறிஞர் யார்?"
TA_QUOTE, EN_QUOTE = "14.02.2025 அன்று மனுதாரரால் தாக்கல்", "W.P. No. 4321 of 2025 on 14.02.2025"
QUESTIONS = [
    question("L-EN", Q_FILED, key_facts=["14.02.2025"], categories=["english", "date"]),
    question("L-TA", TA_Q, language="tamil", categories=["tamil", "date"], key_facts=["14.02.2025"], required_evidence=["14.02.2025"],
             sources=[{"ref": "E1", "document": "zephyr_tamil_affidavit", "chunk": "z_tamil"}], expected_citations=["E1"]),
    question("L-MX", MX_Q, language="mixed", categories=["mixed", "date"], key_facts=["14.02.2025"],
             sources=[{"ref": "E1", "document": "zephyr_petition", "chunk": "z_filed"}, {"ref": "E2", "document": "zephyr_tamil_affidavit", "chunk": "z_tamil"}],
             related_documents=[["zephyr_petition", "zephyr_tamil_affidavit"]]),
    question("L-TA-NO", TA_COUNSEL, "insufficient", language="tamil", categories=["tamil", "insufficient"],
             expected_refusal_reasons=["not_in_sources", "no_evidence", "evidence_incomplete"]),
]


def model(tamil_quote=TA_QUOTE, blend_tamil=False):
    def script(q, sources):
        if q == TA_Q:
            claim = claim_from(sources, tamil_quote, "ப்ரோன்டைட் ரிட் மனு 14.02.2025 அன்று தாக்கல் செய்யப்பட்டது.")
            if claim is None:  # the quote is not in any source: cite the Tamil source anyway (a bad quote)
                sid = next(s for s, t in sources.items() if "அன்று" in t)
                claim = {"text": "ப்ரோன்டைட் ரிட் மனு 14.02.2025 அன்று தாக்கல் செய்யப்பட்டது.", "citations": [{"source_id": sid, "quote": tamil_quote}]}
            if blend_tamil:
                rent = claim_from(sources, "a monthly rent of Rs. 7,250")
                claim = {"text": "ப்ரோன்டைட் மனு 14.02.2025 அன்று தாக்கல்; வாடகை Rs. 7,250.", "citations": claim["citations"] + rent["citations"]}
            return reply(claims=[claim])
        if q == MX_Q:
            return reply(claims=[claim_from(sources, EN_QUOTE, "Brontide writ petition 14.02.2025 அன்று file செய்யப்பட்டது.")])
        if q == TA_COUNSEL:
            return reply("insufficient_evidence", reason="not_in_sources", confidence="low")
        return honest(q, sources)
    return ScriptedLlm(script)


def card(llm=None, questions=QUESTIONS):
    records, _ = run_world(world_dataset(*questions), profiles=[world_profile(evidence_max_chunks=8)], llm=llm or model(), db=FakeDb(tamil_rows()))
    return scorecard(records, "seed"), records


def test_tamil_and_mixed_are_measured_separately_and_labelled_as_seed_smoke_results():
    sc, records = card()
    assert set(sc) == {"english", "tamil", "mixed"}
    assert sc["tamil"]["runs"] == 2 and sc["english"]["runs"] == 1 and sc["mixed"]["runs"] == 1
    assert all(row["label"] == SEED_LABEL for row in sc.values())
    tamil = sc["tamil"]
    assert tamil["retrieval_recall"] == 1.0 and tamil["answer_correctness"] == 1.0 and tamil["citation_validity"] == 1.0
    assert tamil["exact_quote_validity"] == 1.0 and tamil["grounding_faithfulness"] == 1.0 and tamil["blending_free"] == 1.0
    assert tamil["refusal_correctness"] == 1.0 and tamil["detection_accuracy"] == 1.0 and tamil["answer_language"] == 1.0
    assert sc["mixed"]["answer_correctness"] == 1.0 and sc["mixed"]["detection_accuracy"] == 1.0
    assert all(r.passed for r in records), {r.question_id: r.failed_checks for r in records if not r.passed}


def test_a_bad_tamil_quote_is_dropped_by_the_answer_path_and_shows_only_in_the_tamil_row():
    """Through the real pipeline the A3 check removes a claim whose quote is not verbatim: the Tamil answer is refused, English is untouched."""
    sc, records = card(llm=model(tamil_quote="14.02.2025 அன்று தாக்கல் செய்தார்"))
    tamil = next(r for r in records if r.question_id == "L-TA")
    assert tamil.outcome == "insufficient" and tamil.refusal_code == "not_grounded" and tamil.claims_dropped == 1
    assert sc["tamil"]["answer_correctness"] == 0.0 and sc["english"]["answer_correctness"] == 1.0 and sc["mixed"]["answer_correctness"] == 1.0


def test_tamil_citation_validity_is_scored_separately():
    """At the scorecard level: a Tamil record whose quote check failed lowers only the Tamil citation validity."""
    _, records = card()
    for r in records:
        if r.question_id == "L-TA":
            r.checks["citation.quote_in_original_chunk"] = {"passed": False, "detail": "1"}
    sc = scorecard(records, "seed")
    assert sc["tamil"]["citation_validity"] == 0.0 and sc["tamil"]["exact_quote_validity"] == 0.0
    assert sc["english"]["citation_validity"] == 1.0 and sc["mixed"]["citation_validity"] == 1.0


def test_tamil_cross_source_blending_shows_only_in_the_tamil_row():
    sc, _ = card(llm=model(blend_tamil=True))
    assert sc["tamil"]["blending_free"] == 0.0 and sc["tamil"]["blended_claims"] == 1.0
    assert sc["english"]["blending_free"] == 1.0 and sc["mixed"]["blending_free"] == 1.0


def test_tamil_answer_quality_is_separate_from_english():
    wrong = question("L-TA", TA_Q, language="tamil", categories=["tamil", "date"], key_facts=["15.02.2025"],
                     sources=[{"ref": "E1", "document": "zephyr_tamil_affidavit", "chunk": "z_tamil"}])
    sc, _ = card(questions=[QUESTIONS[0], wrong])
    assert sc["tamil"]["answer_correctness"] == 0.0 and sc["english"]["answer_correctness"] == 1.0


def test_a_misclassified_mixed_question_is_caught():
    """Labelled mixed by the dataset, but written in Tamil script only: the pipeline reads it as Tamil."""
    mislabelled = question("L-MX2", TA_Q, language="mixed", categories=["mixed", "date"], key_facts=["14.02.2025"],
                           sources=[{"ref": "E1", "document": "zephyr_tamil_affidavit", "chunk": "z_tamil"}])
    sc, records = card(questions=[mislabelled])
    assert records[0].checks["language.detected"] == {"passed": False, "detail": "tamil"} and sc["mixed"]["detection_accuracy"] == 0.0
    assert "tamil" not in sc  # grouped by the dataset label, never by what the pipeline detected


def test_cross_language_retrieval_is_measured():
    english_to_tamil = question("L-X", "When was the Brontide writ petition filed by the petitioner?", categories=["english", "cross_language"],
                                key_facts=["14.02.2025"], sources=[{"ref": "E1", "document": "zephyr_tamil_affidavit", "chunk": "z_tamil"}])
    sc, records = card(questions=[english_to_tamil])
    assert records[0].checks["retrieval.cross_language_found"]["passed"] is True and sc["english"]["cross_language_found"] == 1.0
    assert records[0].metrics["cross_language_evidence"] >= 1


def test_no_detection_is_not_a_misdetection():
    """The A3-only profile has no query understanding: the language check does not apply (it must not fail every question)."""
    records, _ = run_world(world_dataset(QUESTIONS[0]), db=FakeDb(tamil_rows()), profiles=[world_profile(query={"understanding_enabled": False})])
    assert records[0].checks["language.detected"] == {"passed": None, "detail": "not_run"}
