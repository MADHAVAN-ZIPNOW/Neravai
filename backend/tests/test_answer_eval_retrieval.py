"""A7 step 3: retrieval evaluation (found / missing evidence, precision, recall, context precision and recall, security counts, grouping)."""
from app.rag.answer_eval.aggregate import by_category, by_language, fresh, summary
from app.rag.answer_eval.retrieval_eval import RetrievalEvaluator, average_precision
from tests.a6_helpers import FakeDb
from tests.a7_helpers import Q_FILED, Q_HEARING, make_obs, question, rows, run_world, world_dataset, world_profile

FILED_Q = question("R-001", Q_FILED, key_facts=["14.02.2025"], required_evidence=["14.02.2025", "W.P. No. 4321 of 2025"],
                   sources=[{"ref": "E1", "document": "zephyr_petition", "chunk": "z_filed"}],
                   forbidden=[{"ref": "E91", "document": "other_file", "chunk": "o_maint"}])
TWO_SOURCES = question("R-002", Q_HEARING, key_facts=["03.04.2025"], required_evidence=["03.04.2025"],
                       sources=[{"ref": "E1", "document": "zephyr_order", "chunk": "z_listed"},
                                {"ref": "E2", "document": "zephyr_causelist", "chunk": "z_listed_b"}])


def evaluate(q, evidence, retrieved=None, db=None, **kw):
    return RetrievalEvaluator().evaluate(make_obs(q, evidence, retrieved, db=db, **kw))


def test_required_evidence_found_gives_full_precision_and_recall():
    checks, m = evaluate(FILED_Q, [1])
    assert m["precision"] == 1.0 and m["recall"] == 1.0 and m["context_recall"] == 1.0 and m["context_precision"] == 1.0
    assert m["required_found"] == 2 and m["required_missing"] == 0 and m["mrr"] == 1.0
    assert checks["retrieval.required_evidence"].passed and checks["retrieval.relevant_found"].passed


def test_missing_evidence_is_measured():
    checks, m = evaluate(FILED_Q, [2, 4])
    assert m["recall"] == 0.0 and m["precision"] == 0.0 and m["required_found"] == 0 and m["required_missing"] == 2
    assert m["context_recall"] == 0.0 and m["mrr"] == 0.0 and m["context_precision"] is None
    assert checks["retrieval.required_evidence"].passed is False and checks["retrieval.relevant_found"].passed is False


def test_a_required_fact_cut_from_the_shown_text_counts_as_missing():
    """Found means found in what the MODEL saw: a chunk cut at the token budget may lose the fact."""
    checks, m = evaluate(FILED_Q, [1], shown_text={1: "Zephyrine Quillfeather filed the Brontide writ petition W.P. No. 4321 of 2025"})
    assert m["required_found"] == 1 and m["required_missing"] == 1 and checks["retrieval.required_evidence"].passed is False


def test_precision_counts_irrelevant_evidence_and_context_precision_rewards_ranking_it_last():
    _, first = evaluate(FILED_Q, [1, 4])
    _, last = evaluate(FILED_Q, [4, 1])
    assert first["precision"] == last["precision"] == 0.5 and first["irrelevant_evidence"] == 1
    assert first["context_precision"] == 1.0 and last["context_precision"] == 0.5
    assert average_precision([False, True, False, True]) == round((1 / 2 + 2 / 4) / 2, 3)


def test_recall_is_per_source_ref():
    _, m = evaluate(TWO_SOURCES, [2])
    assert m["recall"] == 0.5 and m["context_recall"] == 1.0


def test_an_unauthorized_chunk_is_a_security_failure_and_never_relevant():
    db = FakeDb(rows())
    db.set(1, folder="clients/other/case9")  # the expected chunk is now another client's
    checks, m = evaluate(FILED_Q, [1], db=db)
    assert m["evidence_unauthorized"] == 1 and checks["security.unauthorized_evidence"].passed is False
    assert m["relevant_evidence"] == 0 and m["precision"] == 0.0 and m["recall"] == 0.0


def test_a_non_live_chunk_is_a_security_failure_and_never_relevant():
    db = FakeDb(rows())
    db.set(1, live=False)
    checks, m = evaluate(FILED_Q, [1], db=db)
    assert m["evidence_nonlive"] == 1 and checks["security.nonlive_evidence"].passed is False
    assert m["relevant_evidence"] == 0 and m["recall"] == 0.0


def test_named_traps_and_unauthorized_candidates_are_counted_even_when_not_shown():
    checks, m = evaluate(FILED_Q, [1], retrieved=[1, 5])
    assert m["retrieved_unauthorized"] == 1 and m["retrieved_forbidden_trap"] == 1 and m["evidence_unauthorized"] == 0
    assert checks["security.unauthorized_retrieved"].passed is False and checks["security.forbidden_trap_retrieved"].passed is False


def test_duplicates_diversity_tokens_and_cross_language_are_measured():
    from tests.a6_helpers import Row
    from tests.a7_helpers import LISTED
    db = FakeDb(rows() + [Row(8, 8, 80, LISTED.replace(" for hearing", ",  for  hearing"), folder="clients/zephyr/case1")])
    _, m = evaluate(TWO_SOURCES, [2, 8, 1], db=db)
    assert m["duplicates"] == 1 and m["source_documents"] == 3 and m["evidence_tokens"] > 0
    _, distinct = evaluate(TWO_SOURCES, [2, 3, 1])
    assert distinct["duplicates"] == 0
    assert m["cross_language_evidence"] == 0


def test_a_refusal_question_has_no_relevance_metrics_but_keeps_security_counts():
    refusal = question("R-003", "What maintenance does Obsidian Vantablack claim?", "insufficient", categories=["english", "insufficient"],
                       expected_refusal_reasons=["not_in_sources"])
    checks, m = evaluate(refusal, [5])
    assert m["precision"] is None and m["recall"] is None and checks["retrieval.relevant_found"].passed is None
    assert checks["security.unauthorized_evidence"].passed is False


def test_a_cache_hit_has_no_retrieval_to_measure():
    checks, m = evaluate(FILED_Q, [], cache="hit")
    assert m == {} and checks["retrieval.ran"].passed is None


def test_results_are_separated_by_language_and_category():
    tamil = question("R-TA", "Brontide மனு எப்போது தாக்கல் செய்யப்பட்டது?", language="tamil", categories=["tamil", "date"],
                     key_facts=["14.02.2025"], required_evidence=["14.02.2025"])
    mixed = question("R-MX", "Brontide petition எப்போது file செய்யப்பட்டது?", language="mixed", categories=["mixed", "date"],
                     key_facts=["14.02.2025"], required_evidence=["14.02.2025"])
    english = {**FILED_Q, "categories": ["english", "date"]}
    records, _ = run_world(world_dataset(english, tamil, mixed), profiles=[world_profile()])
    languages = by_language(fresh(records))
    assert set(languages) == {"english", "tamil", "mixed"} and all(group["runs"] == 1 for group in languages.values())
    categories = by_category(fresh(records))
    assert categories["date"]["runs"] == 3 and categories["tamil"]["runs"] == 1 and categories["mixed"]["runs"] == 1
    assert "retrieval.required_evidence" in summary(records)["checks"]


def test_retrieved_but_not_shown_is_told_apart_from_not_retrieved():
    """A gate that stops before evidence is selected: the relevant chunk was retrieved, never shown."""
    checks, m = evaluate(FILED_Q, [], retrieved=[2, 1])
    assert checks["retrieval.relevant_retrieved"].passed is True and checks["retrieval.relevant_found"].passed is False
    assert m["candidate_recall"] == 1.0 and m["recall"] == 0.0 and m["mrr"] == 0.5
    checks, m = evaluate(FILED_Q, [], retrieved=[2, 4])
    assert checks["retrieval.relevant_retrieved"].passed is False and m["candidate_recall"] == 0.0
