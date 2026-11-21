"""A7 step 5: citation and grounding evaluation."""
from app.rag.answer_eval.citation_eval import CitationEvaluator, stitched
from app.rag.models import GroundingInfo
from tests.a6_helpers import FakeDb
from tests.a7_helpers import FILED, LISTED, Q_FILED, answer_of, make_obs, question, rows

QUOTE = "filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025"
CLAIM = "Zephyrine Quillfeather filed the Brontide writ petition on 14.02.2025."
Q = question("C-001", Q_FILED, key_facts=["14.02.2025"], expected_citations=["E1"], expected_quotes={"E1": ["14.02.2025"]},
             forbidden=[{"ref": "E91", "document": "other_file", "chunk": "o_maint"}])


def run(lines, evidence=(1, 2), db=None, shown_text=None, patch=None, **answer_kw):
    db = db or FakeDb(rows())
    answer = answer_of(Q_FILED, lines, db=db, **answer_kw)
    if patch:
        answer = answer.model_copy(update={"citations": [c.model_copy(update=patch) for c in answer.citations]})
    return CitationEvaluator().evaluate(make_obs(Q, list(evidence), answer=answer, db=db, shown_text=shown_text))


def failed(checks):
    return sorted(name for name, c in checks.items() if c.passed is False)


def test_a_valid_citation_passes():
    checks, m = run([(CLAIM, [(1, QUOTE)])])
    assert failed(checks) == [] and m["citations"] == 1 and m["claims_supported"] == 1 and m["grounding_failure_rate"] == 0.0


def test_a_missing_citation_fails():
    checks, _ = run([(CLAIM, [])])
    assert "citation.present" in failed(checks)


def test_a_fabricated_citation_fails():
    """Chunk 4 exists and is visible to the user, but it was never shown to the model."""
    checks, m = run([("The Quillfeather tenancy fixed a monthly rent of Rs. 7,250.", [(4, "a monthly rent of Rs. 7,250")])], evidence=(1, 2))
    assert "citation.shown_to_model" in failed(checks) and m["citations_fabricated"] == 1
    checks, _ = run([(CLAIM, [(99, QUOTE)])])
    assert {"citation.exists", "citation.shown_to_model"} <= set(failed(checks))


def test_an_unauthorized_citation_fails():
    checks, m = run([("Obsidian Vantablack claims maintenance of Rs. 31,000.", [(5, "maintenance of Rs. 31,000 per month")])], evidence=(1, 5))
    assert {"security.unauthorized_citation", "security.forbidden_trap_cited"} <= set(failed(checks)) and m["citations_unauthorized"] == 1


def test_a_non_live_citation_fails():
    db = FakeDb(rows())
    db.set(1, live=False)
    checks, m = run([(CLAIM, [(1, QUOTE)])], db=db)
    assert "security.nonlive_citation" in failed(checks) and m["citations_nonlive"] == 1


def test_an_exact_quote_mismatch_fails():
    checks, m = run([(CLAIM, [(1, "filed the writ petition on 14.02.2025")])])
    assert {"citation.quote_in_prompt_evidence", "citation.quote_in_original_chunk"} <= set(failed(checks))
    assert m["quotes_not_in_original"] == 1


def test_a_quote_in_the_prompt_but_not_in_the_original_chunk_fails():
    shown = {1: FILED + " Code note: hearing fixed on 14.02.2025 in chambers."}
    checks, _ = run([("The hearing was fixed on 14.02.2025 in chambers.", [(1, "hearing fixed on 14.02.2025 in chambers")])], shown_text=shown)
    assert "citation.quote_in_original_chunk" in failed(checks) and "citation.quote_in_prompt_evidence" not in failed(checks)


def test_a_quote_in_the_original_chunk_but_not_in_the_prompt_evidence_fails():
    shown = {1: "Zephyrine Quillfeather filed the Brontide writ petition"}  # cut at the token budget
    checks, _ = run([(CLAIM, [(1, QUOTE)])], shown_text=shown)
    assert "citation.quote_in_prompt_evidence" in failed(checks) and "citation.quote_in_original_chunk" not in failed(checks)


def test_cross_source_quote_stitching_fails():
    glued = "W.P. No. 4321 of 2025 ... listed the Brontide matter for hearing"
    checks, m = run([(CLAIM, [(1, glued)])])
    assert "citation.no_stitched_quotes" in failed(checks) and m["quotes_stitched"] == 1
    assert stitched("on 14.02.2025 before the Marrowvale registry listed the Brontide matter", FILED, [LISTED])
    assert not stitched(QUOTE, FILED, [LISTED])


def test_wrong_source_attribution_fails():
    """The filing date cited to the hearing order: the quote does not carry it."""
    checks, _ = run([(CLAIM, [(2, "listed the Brontide matter for hearing on 03.04.2025")])])
    assert "citation.supports_claim" in failed(checks) and "citation.expected_source_cited" in failed(checks)


def test_wrong_page_or_section_and_a_source_link_fail():
    checks, m = run([(CLAIM, [(1, QUOTE)])], patch={"page_start": 3, "page_end": 3})
    assert "citation.metadata_correct" in failed(checks) and m["citations_bad_metadata"] == 1
    checks, _ = run([(CLAIM, [(1, QUOTE)])], patch={"section": "PRAYER"})
    assert "citation.metadata_correct" in failed(checks)
    checks, _ = run([(CLAIM, [(1, QUOTE)])], url="/api/v1/documents/1/view")
    assert "citation.source_link" in failed(checks)


def test_a_marker_missing_from_the_text_fails():
    checks, _ = run([(CLAIM, [(1, QUOTE)])], patch={"marker": 7})
    assert "citation.markers_valid" in failed(checks)


def test_expected_quotes_are_checked_for_cited_refs():
    checks, _ = run([("Zephyrine Quillfeather filed the Brontide writ petition W.P. No. 4321.", [(1, "filed the Brontide writ petition W.P. No. 4321")])])
    assert "citation.expected_quotes" in failed(checks)


def test_grounding_counts_and_rates():
    grounding = GroundingInfo(claims_proposed=4, claims_kept=2, claims_dropped=2, citations_removed=3)
    lines = [(CLAIM, [(1, QUOTE)]), ("The Brontide matter was decided on 14.02.2025.", [(1, "before the Marrowvale bench")])]
    checks, m = run(lines, grounding=grounding)
    assert m["claims_with_valid_citations"] == 2 and m["claims_with_valid_quotes"] == 2 and m["claims_supported"] == 1
    assert m["claims_failing_grounding"] == 1 and m["grounding_failure_rate"] == 0.5
    assert m["citation_removal_rate"] == round(3 / (3 + 1), 3)


def test_a_refusal_has_no_citation_checks():
    obs = make_obs(Q, [1], answer=answer_of(Q_FILED, [], refusal_code="not_in_sources"))
    checks, m = CitationEvaluator().evaluate(obs)
    assert checks["citation.applicable"].passed is None and m["citations"] == 0
