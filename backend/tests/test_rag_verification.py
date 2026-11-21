"""Citation validation and grounding, one rule at a time, with the edge cases that matter for Tamil, numbers and tables."""
import pytest

from app.rag.models import EvidenceItem, EvidencePack, ModelCitation, ModelClaim
from app.rag.verification.citations import check_citations
from app.rag.verification.compose import answer_text, build_citations, final_confidence, number_markers, valid_conflicts
from app.rag.verification.grounding import GroundedClaim, check_grounding
from app.rag.verification.text import normalize, number_runs, quote_fragments, quote_is_in

TEXT_1 = "The petitioner Rajan filed W.P. No. 1234 of 2024 on 12.03.2023 seeking refund of the court fee of Rs. 4.50."
TEXT_2 = "Survey | Extent | Owner\n78 | 4.50 | Rajan\n79 | 3.25 | Kumar"
TAMIL = "மனுதாரர் ராஜன் 12.03.2023 அன்று நீதிமன்ற கட்டணத்தை திரும்பப் பெறக் கோரி மனு தாக்கல் செய்தார்."


def item(source_id, text, chunk_id=None, document_id=None, **changes):
    n = int(source_id[1:])
    base = dict(source_id=source_id, chunk_id=chunk_id or n, document_id=document_id or n, document_version_id=n * 10, version_number=1, page_start=n,
                page_end=n, section_title="FACTS", text=text, tokens=10)
    return EvidenceItem(**{**base, **changes})


ITEMS = {"S1": item("S1", TEXT_1), "S2": item("S2", TEXT_2), "S3": item("S3", TAMIL)}


def claim(text, sources, quote):
    return ModelClaim(text=text, citations=tuple(ModelCitation(source_id=s, quote=quote) for s in sources))


def grounded_claim(text, sources, quote):
    return GroundedClaim(text, tuple(ModelCitation(source_id=s, quote=quote) for s in sources))


# ---- text helpers ----

def test_normalize_ignores_case_spacing_quote_style_and_zero_width_characters():
    assert normalize("  The  “Court”\n\tsaid – yes​ ") == 'the "court" said - yes'
    assert normalize("தமிழ்  உரை") == "தமிழ் உரை"


def test_a_quote_must_be_an_exact_excerpt_not_a_paraphrase():
    assert quote_is_in("filed W.P. No. 1234 of 2024 on 12.03.2023", TEXT_1, 8)
    assert quote_is_in("FILED  w.p. no. 1234\nof 2024", TEXT_1, 8)  # spacing and case do not matter
    assert not quote_is_in("filed W.P. No. 1234 of 2024 on 12.03.2024", TEXT_1, 8)  # one digit changed
    assert not quote_is_in("Rajan sued over the fee", TEXT_1, 8)
    assert quote_is_in("78 | 4.50 | Rajan", TEXT_2, 8) and not quote_is_in("78 | 5.50 | Rajan", TEXT_2, 8)


def test_quotes_work_for_tamil_text():
    assert quote_is_in("12.03.2023 அன்று நீதிமன்ற கட்டணத்தை", TAMIL, 8) and not quote_is_in("12.03.2023 அன்று நீதிமன்ற கட்டணத்தை மறுத்தார்", TAMIL, 8)


def test_a_quote_that_is_too_short_or_empty_proves_nothing():
    assert not quote_is_in("the", TEXT_1, 8) and not quote_is_in("", TEXT_1, 8) and not quote_is_in("   ", TEXT_1, 8)
    assert not quote_is_in("court fee", TEXT_1, 12)  # shorter than the configured minimum


def test_an_ellipsis_may_skip_text_but_every_part_must_be_exact_and_the_total_long_enough():
    assert quote_fragments("filed W.P. No. 1234 ... seeking refund") == ["filed w.p. no. 1234", "seeking refund"]
    assert quote_is_in("filed W.P. No. 1234 ... seeking refund of the court fee", TEXT_1, 8)
    assert quote_is_in("filed W.P. No. 1234 … court fee of Rs. 4.50", TEXT_1, 8)
    assert not quote_is_in("filed W.P. No. 1234 ... invented words here", TEXT_1, 8)
    assert not quote_is_in("a ... b ... c", "a b c", 4)  # fragments shorter than 4 characters are not evidence


def test_number_runs_find_digit_runs_of_two_or_more_and_read_tamil_digits():
    assert number_runs("on 12.03.2023 Rs. 4.50 section 7") == {"12", "03", "2023", "50"}
    assert number_runs("௧௨.௦௩.௨௦௨௩") == {"12", "03", "2023"}
    assert number_runs("no numbers here, only 1 and 2") == set()


# ---- citation validation ----

def test_unknown_sources_are_removed_and_a_claim_left_with_none_is_dropped():
    report = check_citations([claim("a", ["S1", "S9"], "q"), claim("b", ["S9"], "q")], ITEMS, {1, 2, 3})
    assert [(c.claim.text, c.source_ids) for c in report.claims] == [("a", ("S1",))]
    assert (report.citations_removed, report.claims_dropped) == (2, 1) and report.reasons["unknown_source"] == 2


def test_sources_the_user_may_not_see_or_that_are_no_longer_live_are_removed():
    report = check_citations([claim("a", ["S1", "S2"], "q")], ITEMS, {2})  # chunk 1 is hidden (access scope) or its version was superseded
    assert [c.source_ids for c in report.claims] == [("S2",)] and report.reasons["not_live_or_not_authorized"] == 1
    none_visible = check_citations([claim("a", ["S1"], "q")], ITEMS, set())
    assert none_visible.claims == [] and none_visible.claims_dropped == 1


def test_repeated_citations_to_the_same_source_are_collapsed():
    report = check_citations([claim("Same statement.", ["S1", "S1", "S2"], "q")], ITEMS, {1, 2})
    assert report.claims[0].source_ids == ("S1", "S2")


# ---- grounding ----

def grounded(claims, min_chars=8):
    return check_grounding(check_citations(claims, ITEMS, {1, 2, 3}).claims, ITEMS, min_chars)


def test_a_claim_with_an_exact_quote_and_matching_numbers_is_kept():
    report = grounded([claim("The petition was filed on 12.03.2023.", ["S1"], "filed W.P. No. 1234 of 2024 on 12.03.2023")])
    assert len(report.claims) == 1 and report.claims[0].source_ids == ("S1",) and report.claims_dropped == 0


def test_a_citation_to_a_source_that_does_not_contain_the_quote_is_removed_the_other_stays():
    report = grounded([claim("Rajan owns survey 78.", ["S1", "S2"], "78 | 4.50 | Rajan")])
    assert report.claims[0].source_ids == ("S2",) and report.citations_removed == 1


def test_a_claim_whose_quote_is_in_none_of_its_cited_sources_is_dropped():
    report = grounded([claim("The court dismissed it.", ["S1"], "the petition was dismissed with costs")])
    assert report.claims == [] and report.claims_dropped == 1 and report.reasons["quote_not_in_cited_source"] == 1


@pytest.mark.parametrize("wrong", ["The petition was filed on 12.03.2021.", "The fee was Rs. 450.", "W.P. No. 9999 of 2024 was filed.",
                                    "The petition was filed on 13.03.2023."])
def test_a_changed_or_invented_number_drops_the_claim_even_with_a_genuine_quote(wrong):
    report = grounded([claim(wrong, ["S1"], "filed W.P. No. 1234 of 2024 on 12.03.2023")])
    assert report.claims == [] and report.reasons["number_not_in_cited_source"] == 1


def test_numbers_are_matched_across_notations_of_the_same_digits_but_not_across_values():
    assert grounded([claim("The matter is W.P. 1234/2024 from 2024.", ["S1"], "filed W.P. No. 1234 of 2024")]).claims
    assert grounded([claim("The area is 4.50.", ["S2"], "78 | 4.50 | Rajan")]).claims
    assert not grounded([claim("The area is 4.55.", ["S2"], "78 | 4.50 | Rajan")]).claims


def test_a_claim_in_english_about_a_tamil_source_is_checked_by_its_numbers_and_quote_only():
    report = grounded([claim("The petition was filed on 12.03.2023.", ["S3"], "12.03.2023 அன்று நீதிமன்ற கட்டணத்தை")])
    assert len(report.claims) == 1
    assert not grounded([claim("The petition was filed on 12.03.2024.", ["S3"], "12.03.2023 அன்று நீதிமன்ற கட்டணத்தை")]).claims


def test_single_digit_numbers_are_not_checked_because_they_prove_nothing():
    assert grounded([claim("There was 1 petition.", ["S1"], "filed W.P. No. 1234 of 2024")]).claims


def test_a_repeated_statement_is_kept_once_and_a_bad_first_copy_cannot_shadow_a_good_one():
    good_quote, bad_quote = "filed W.P. No. 1234 of 2024", "this quote is not in any source"
    report = grounded([claim("The petition was filed.", ["S1"], bad_quote), claim("the  petition was FILED.", ["S1"], good_quote),
                       claim("The petition was filed.", ["S1"], good_quote)])
    assert [c.text for c in report.claims] == ["the petition was FILED."] and report.claims_dropped == 1  # the first copy failed, the second stands


def test_claims_keep_only_their_supporting_sources_with_cleaned_text():
    report = grounded([claim("  spaced \n out  claim 12.03.2023 ", ["S1"], "  filed W.P. No. 1234 of 2024 on 12.03.2023 ")])
    assert report.claims[0].text == "spaced out claim 12.03.2023" and report.claims[0].citations[0].quote == "filed W.P. No. 1234 of 2024 on 12.03.2023"


# ---- composing the answer ----

CLAIMS = [grounded_claim("First point.", ("S2", "S1"), "q1"), grounded_claim("Second point.", ("S1",), "q2"), grounded_claim("Third.", ("S3",), "q3")]


def test_markers_are_numbered_by_first_use_and_every_claim_carries_its_markers():
    markers = number_markers(CLAIMS)
    assert markers == {"S2": 1, "S1": 2, "S3": 3}
    assert answer_text(CLAIMS, markers, (), "q") == "First point. [1][2]\nSecond point. [2]\nThird. [3]"


def test_citations_follow_marker_order_with_their_verified_quotes_and_locations():
    citations = build_citations(CLAIMS, number_markers(CLAIMS), ITEMS)
    assert [(c.marker, c.chunk_id, c.document_id) for c in citations] == [(1, 2, 2), (2, 1, 1), (3, 3, 3)]
    assert citations[1].quotes == ["q1", "q2"] and citations[0].page_start == 2 and citations[0].section == "FACTS" and citations[0].version == 1


def test_a_conflict_counts_only_with_two_different_cited_sources():
    markers = number_markers(CLAIMS)
    assert valid_conflicts(["S1", "S2"], markers, ITEMS) == ("S1", "S2")
    assert valid_conflicts(["S1", "S1"], markers, ITEMS) == () and valid_conflicts(["S1", "S9"], markers, ITEMS) == ()
    assert "disagree" in answer_text(CLAIMS, markers, ("S1", "S2"), "q") and "முரண்படுகின்றன" in answer_text(CLAIMS, markers, ("S1", "S2"), TAMIL)


def pack(truncated=False):
    return EvidencePack(items=tuple(item(f"S{n}", "t", truncated=truncated and n == 1) for n in (1, 2)))


def confidence(model="high", claims=CLAIMS, **flags):
    base = dict(proposed=len(claims), citations_removed=0, degraded=False, partial=False, conflicts=False)
    return final_confidence(model, claims, ITEMS, pack(flags.pop("truncated", False)), **{**base, **flags})


def test_confidence_is_the_lower_of_the_models_value_and_what_the_checks_allow():
    assert confidence("high") == "high" and confidence("medium") == "medium" and confidence("low") == "low"
    one_document = [grounded_claim("a", ("S1",), "q")]
    assert confidence("high", one_document) == "medium"
    assert confidence("high", proposed=5) == "medium" and confidence("high", citations_removed=1) == "medium"
    assert confidence("high", degraded=True) == "medium" and confidence("high", truncated=True) == "medium"
    assert confidence("high", partial=True) == "low" and confidence("high", conflicts=True) == "low"
    assert confidence("low", one_document) == "low"


# ---- one quote per source ----

def test_each_citation_is_checked_against_its_own_source_only():
    two = ModelClaim(text="Rajan owns survey 78; the petition was filed on 12.03.2023.", citations=(
        ModelCitation(source_id="S1", quote="filed W.P. No. 1234 of 2024 on 12.03.2023"), ModelCitation(source_id="S2", quote="78 | 4.50 | Rajan")))
    report = check_grounding(check_citations([two], ITEMS, {1, 2, 3}).claims, ITEMS, 8)
    assert [(c.source_id, c.quote) for c in report.claims[0].citations] == [("S1", "filed W.P. No. 1234 of 2024 on 12.03.2023"), ("S2", "78 | 4.50 | Rajan")]


def test_a_quote_stitched_together_from_two_sources_is_not_in_either_and_is_dropped():
    stitched = claim("Both statements.", ["S1", "S2"], TEXT_1 + " " + TEXT_2)
    report = check_grounding(check_citations([stitched], ITEMS, {1, 2, 3}).claims, ITEMS, 8)
    assert report.claims == [] and report.citations_removed == 2 and report.claims_dropped == 1


def test_the_other_citation_of_a_claim_survives_when_one_quote_is_wrong():
    mixed = ModelClaim(text="The petition was filed on 12.03.2023.", citations=(
        ModelCitation(source_id="S1", quote="filed W.P. No. 1234 of 2024 on 12.03.2023"), ModelCitation(source_id="S2", quote="a quote that is not there")))
    report = check_grounding(check_citations([mixed], ITEMS, {1, 2, 3}).claims, ITEMS, 8)
    assert report.claims[0].source_ids == ("S1",) and report.citations_removed == 1
