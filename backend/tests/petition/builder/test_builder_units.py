"""Unit tests for the small parts of the template builder. Pure Python: no database, no model, no network."""
import os

from tests.petition.fakes import uid
import pytest

from app.petition.builder import source_storage
from app.petition.builder.clauses import rule_verdict, split_clause
from app.petition.builder.detect import find_structured
from app.petition.builder.extract import UnsupportedFile, detect_kind
from app.petition.builder.identify import identify
from app.petition.builder.match import Candidate, fingerprint, similarity, suggest
from app.petition.builder.model import Para
from app.petition.builder.names import find_people, take_name
from app.petition.builder.naming import next_version, resolve, slug
from app.petition.builder.registry import parse_date
from app.petition.builder.segment import split_sections


def kinds(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for hit in find_structured(text):
        out.setdefault(hit.kind, []).append(text[hit.start:hit.end])
    return out


# detection ---------------------------------------------------------------------------------------------------------
def test_dates_amounts_and_ids_are_found_in_english_and_tamil():
    found = kinds("On 12.08.2019 and 5th March 2020 he paid Rs. 5,00,000/- (FIR No. 123/2020), HMOP No. 245/2024, age 32 வயது")
    assert found["date"] == ["12.08.2019", "5th March 2020"]
    assert found["amount"] == ["5,00,000"]  # only the number: 'Rs.' and '/-' stay in the template
    assert found["fir_number"] == ["123/2020"] and found["case_number"] == ["245"] and found["case_year"] == ["2024"]
    assert kinds("சுமார் 36 வயது")["age"] == ["36"]
    assert kinds("கடந்த 12 மார்ச் 2019 அன்று")["date"]


def test_statute_numbers_and_door_numbers_are_not_facts():
    assert kinds("Section 13(1)(ia) of the Hindu Marriage Act, 1955; No.5/12, Gandhi Street; Order 14(A)") == {}


def test_phone_aadhaar_pincode_and_enrolment_are_found():
    found = kinds("Call 9876543210, Aadhaar 1234 5678 9012, Madurai - 625 020, Ms/1234/2010")
    assert {"phone", "aadhaar", "pincode", "enrolment"} <= set(found)


def test_parse_date_understands_the_usual_indian_forms():
    assert parse_date("12.08.2019") == "2019-08-12" and parse_date("12th August 2019") == "2019-08-12"
    assert parse_date("12 ஆகஸ்ட் 2019") == "2019-08-12" and parse_date("31.02.2019") is None


# names -------------------------------------------------------------------------------------------------------------
def test_a_tamil_title_must_be_a_whole_word():
    """'திரு' (Mr.) must not match the start of 'திருமணம்' (marriage): this once turned ordinary words into names."""
    assert find_people("இந்து திருமணம் நடைபெற்றது") == []
    people = find_people("திரு. கார்த்திக் வந்தார்")
    assert len(people) == 1


def test_names_stop_at_relation_words_and_roman_numerals():
    text = "Thiru Karthik Kumar S/o. Murugan aged 36"
    start = text.index("Karthik")
    assert text[slice(*take_name(text, start))] == "Karthik Kumar"
    assert take_name("II. RESPONDENT", 0) is None


# sections ----------------------------------------------------------------------------------------------------------
def paras(*lines: str) -> list[Para]:
    return [Para(t, 1, i < 2) for i, t in enumerate(lines)]


def test_sections_are_split_at_headings_and_clauses():
    segs = split_sections(paras(
        "IN THE COURT OF THE SUB JUDGE, MADURAI", "HMOP.NO. 1 / 2024", "A. Name ... Petitioner", "Vs", "B. Name ... Respondent",
        "PETITION UNDER SECTION 13(1)(ia) OF THE HINDU MARRIAGE ACT", "1. First clause of the petition.", "2. Second clause here.",
        "PRAYER", "It is prayed that the Court may grant relief.", "VERIFICATION", "Verified at Madurai."))
    assert [s.kind for s in segs] == ["court_heading", "party_block", "title", "clause", "clause", "prayer", "verification"]


def test_a_roman_heading_is_party_details_only_when_it_names_the_party():
    segs = split_sections(paras("COURT", "NO 1", "A ... Petitioner", "Vs", "B ... Respondent", "PETITION UNDER SECTION 9 OF THE ACT",
                                "I. PETITIONER:- lives at the address.", "1. The marriage was solemnized.",
                                "IV. The petitioners have filed no other petition."))
    assert [s.kind for s in segs][-3:] == ["details", "clause", "clause"]


# clauses -----------------------------------------------------------------------------------------------------------
def test_standard_wording_is_kept_and_events_are_removed():
    assert rule_verdict("The Hon'ble Court has jurisdiction as the cause of action arose within its limits.").label == "boilerplate"
    assert rule_verdict("The Respondent beat the Petitioner and abused her every night after the marriage.").label == "narrative"


def test_a_mixed_clause_is_split_sentence_by_sentence():
    decision = split_clause("6. The Respondent drove the Petitioner out of the house. The Hon'ble Court has jurisdiction to entertain "
                            "this petition as the Petitioner resides within its limits.")
    assert "jurisdiction" in decision.kept and "drove" not in decision.kept and decision.removed_sentences == 1


def test_a_doubtful_sentence_is_story_without_a_model_and_follows_the_model_with_one():
    doubtful = "The parties then met again."
    assert split_clause(doubtful).is_story
    assert not split_clause(doubtful, ask=lambda _prompt: "boilerplate").is_story


# identity and naming -----------------------------------------------------------------------------------------------
def test_petition_type_language_and_court_are_read_from_the_title():
    identity = identify("PETITION UNDER SECTION 13(1)(ia) OF THE HINDU MARRIAGE ACT", "IN THE COURT OF THE SUB JUDGE, MADURAI",
                        "english text " * 20, "dissolve the marriage by a decree of divorce")
    assert identity.petition_type == "divorce_contested_cruelty" and identity.language == "english"
    assert identity.jurisdiction.endswith("Sub Court")
    assert identify("some unknown thing", "COURT", "x", "").petition_type == "other_petition"


def test_template_names_and_versions():
    identity = identify("PETITION UNDER SECTION 13(1)(ia) OF THE HINDU MARRIAGE ACT", "SUB COURT", "english " * 20)
    assert resolve("new_template", identity, None, None, None, set()) == ("tn_divorce_contested_cruelty_english", "1.0")
    assert resolve("new_variant", identity, None, None, "With dowry!", set())[0].endswith("_with_dowry")
    assert resolve("new_version", identity, "tn_x", "1.2", None, set()) == ("tn_x", "1.3")
    taken = {"tn_divorce_contested_cruelty_english"}
    assert resolve("new_template", identity, None, None, None, taken)[0].endswith("_2")  # never reuses another template's name
    assert slug("தமிழ்") == "" and next_version("1.9") == "1.10"


# matching ----------------------------------------------------------------------------------------------------------
A = [("title", "Petition under section 13 of the Act"), ("clause_1", "The petitioner pays {{court_fee_amount}} as court fee"),
     ("prayer", "It is prayed that the court may grant divorce")]


def test_identical_wording_is_a_duplicate_even_if_variable_names_differ():
    renamed = [(i, t.replace("court_fee_amount", "fee")) for i, t in A]
    assert fingerprint(A) == fingerprint(renamed)
    same = suggest(renamed, [Candidate(1, "tn_a", "1.0", None, A)])
    assert same.decision == "duplicate" and same.base_template_id == 1


def test_a_small_change_is_a_new_version_and_a_bigger_one_a_variant():
    near = A + [("clause_2", "The petitioner has not filed any other petition")]
    assert similarity(A, near) > 0.6
    far = [("title", "Writ petition under article 226"), ("clause_1", "The writ is filed against the order dated {{d}}")]
    assert suggest(far, [Candidate(1, "tn_a", "1.0", None, A)]).decision == "new_template"
    assert suggest(A, []).decision == "new_template"


# files -------------------------------------------------------------------------------------------------------------
def test_only_real_pdf_and_docx_files_are_accepted():
    assert detect_kind(b"%PDF-1.7 rest") == "pdf"
    for bad in (b"", b"plain text", b"PK\x03\x04 not really a zip"):
        with pytest.raises(UnsupportedFile):
            detect_kind(bad)


def test_source_files_live_under_the_build_number_only(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    relative = source_storage.write(uid(7), "docx", b"data")
    assert relative == f"builds/{uid(7)}/source.docx" and source_storage.read(relative) == b"data"
    for bad in ("builds/../etc/passwd", "builds/7/../../x", "/abs/path", "builds/x/source.docx", "builds/7/other.docx"):
        with pytest.raises(ValueError):
            source_storage.read(bad)
    with pytest.raises(ValueError):
        source_storage.write(uid(7), "exe", b"x")
    source_storage.delete(relative)
    assert not os.path.exists(tmp_path / "builds" / str(uid(7)))
    source_storage.delete("../../nonsense")  # never raises


def test_a_numbered_variable_is_named_from_the_words_before_it():
    from app.petition.builder.document import _context_label
    from app.petition.builder.model import TemplateSegment

    seg = TemplateSegment("clause_1", "Clause", "variable_text", "The accused was booked under FIR No. {{reference_number_1}} at the station.", "", [])
    assert _context_label("reference_number_1", [seg], "Reference number 1") == "FIR No (Reference number 1)"
    assert _context_label("amount_9", [seg], "Amount 9") == "Amount 9"  # not found: the plain name
