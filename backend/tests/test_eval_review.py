"""Golden question rules and the lawyer's Excel round-trip. No database."""
from datetime import datetime, timezone

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError

from app.rag.eval import review
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel, dataset_hash

WHEN = datetime(2026, 5, 5, tzinfo=timezone.utc)
SECRET = "confidential wording that must never appear in a message"


def label(**changes):
    return RelevanceLabel(**{"document_key": "clients/raja/case1", "page_start": 1, "page_end": 2, "evidence_quote": "some evidence", **changes})


def question(**changes):
    return GoldenQuestion(**{"question_id": "Q1", "question": SECRET + "?", "language": "english", "intent": "factual",
                             "labels": [label()], **changes})


def approved(**changes):
    return question(review_status="approved", reviewer="Adv. Mala", reviewed_at=WHEN, **changes)


# ---- the rules ----

def test_a_question_is_ground_truth_only_when_approved_with_reviewer_and_time():
    assert not question().usable and approved().usable
    for status in ("approved", "rejected"):
        with pytest.raises(ValidationError, match="reviewer and a review time"):
            question(review_status=status)
        with pytest.raises(ValidationError, match="reviewer and a review time"):
            question(review_status=status, reviewer="  ", reviewed_at=WHEN)
    assert question(review_status="needs_revision").usable is False  # needs no reviewer yet


def test_an_approved_question_needs_evidence_unless_refusal_is_the_right_answer():
    with pytest.raises(ValidationError, match="needs relevance labels"):
        approved(labels=[])
    assert approved(labels=[], acceptable_refusal=True).usable


def test_expected_facts_are_a_clean_list_and_change_the_dataset_hash():
    assert approved(expected_facts=["  the petition was allowed  "]).expected_facts == ["the petition was allowed"]
    with pytest.raises(ValidationError, match="empty entries"):
        question(expected_facts=["a fact", "   "])
    assert question().expected_facts == []
    assert dataset_hash([approved(expected_facts=["a fact"])]) != dataset_hash([approved()])


def test_tags_pages_language_and_difficulty_are_checked():
    with pytest.raises(ValidationError):
        question(tags=["made_up_tag"])
    with pytest.raises(ValidationError):
        label(page_start=5, page_end=2)
    with pytest.raises(ValidationError):
        question(language="french")
    with pytest.raises(ValidationError):
        question(difficulty="impossible")
    assert question(tags=["case_number", "filtered"]).tags == ["case_number", "filtered"]


def test_the_dataset_hash_follows_approved_questions_and_labels_only():
    base = [approved(), question(question_id="Q2")]
    h = dataset_hash(base)
    assert h == dataset_hash(list(reversed(base)))
    assert dataset_hash([approved(), question(question_id="Q2", question="a draft changed")]) == h  # drafts do not count
    assert dataset_hash([approved(labels=[label(page_end=3)]), base[1]]) != h
    assert dataset_hash([approved(question="a different question")]) != dataset_hash([approved()])


# ---- Excel round-trip ----

def drafts():
    return [question(question_id="D-1", question="first question text", tags=["case_number"], required_filters={"court": "Madras"}),
            question(question_id="D-2", question="second question text", language="tamil", labels=[label(page_end=1), label(page_start=4, page_end=4)])]


def fill(path, edits):
    """Open the exported file as a lawyer would and type into the Questions sheet: edits = {row: {column name: value}}."""
    book = load_workbook(path)
    sheet = book["Questions"]
    columns = {cell.value: cell.column for cell in sheet[1]}
    for row, values in edits.items():
        for name, value in values.items():
            sheet.cell(row=row, column=columns[name], value=value)
    book.save(path)
    return book


def test_the_export_has_the_sheets_columns_evidence_and_a_decision_dropdown(tmp_path):
    path = str(tmp_path / "review.xlsx")
    assert review.export_review(drafts(), path) == 2
    book = load_workbook(path)
    assert book.sheetnames == ["README", "Questions", "Evidence"]
    assert [c.value for c in book["Questions"][1]] == review.QUESTION_COLUMNS
    assert book["Questions"].max_row == 3 and book["Evidence"].max_row == 4  # D-1 has 1 evidence row, D-2 has 2
    assert book["Questions"].data_validations.dataValidation[0].formula1 == '"approved,rejected,needs_change"'
    assert book["Questions"]["B2"].value == "first question text"


def test_expected_facts_round_trip_through_excel_and_the_sheet_says_what_they_are(tmp_path):
    path = str(tmp_path / "review.xlsx")
    review.export_review([question(question_id="D-1", expected_facts=["relief: the order was set aside", "costs of Rs 5000"])], path)
    readme = " ".join(str(row[0].value) for row in load_workbook(path)["README"].iter_rows())
    assert "PROXY" in readme and "expected_facts" in readme
    fill(path, {2: {"decision": "approved", "reviewer": "Adv. Mala", "expected_facts": '["the order was set aside", "costs of Rs 5000"]'}})
    parsed = review.parse_review(path, reviewed_at=WHEN)
    assert parsed.errors == [] and parsed.questions[0].expected_facts == ["the order was set aside", "costs of Rs 5000"]
    fill(path, {2: {"expected_facts": '["ok", ""]'}})
    broken = review.parse_review(path, reviewed_at=WHEN)
    assert broken.questions == [] and "empty entries" in broken.errors[0] and "costs of Rs" not in broken.errors[0]


def test_import_applies_only_rows_with_a_decision_and_stores_the_review(tmp_path):
    path = str(tmp_path / "review.xlsx")
    review.export_review(drafts() + [question(question_id="D-3", question="third question text")], path)
    fill(path, {2: {"decision": "approved", "reviewer": "Adv. Mala", "comment": "checked against the order"},
                3: {"decision": "needs_change", "comment": "wrong page", "question": "second question, corrected"}})
    parsed = review.parse_review(path, reviewed_at=WHEN)
    assert parsed.errors == [] and parsed.skipped == 1
    by_id = {q.question_id: q for q in parsed.questions}
    assert by_id["D-1"].review_status == "approved" and by_id["D-1"].reviewer == "Adv. Mala"
    assert by_id["D-1"].reviewed_at == WHEN and by_id["D-1"].review_comment == "checked against the order"
    assert by_id["D-1"].required_filters == {"court": "Madras"} and by_id["D-1"].tags == ["case_number"]
    assert by_id["D-2"].review_status == "needs_revision" and by_id["D-2"].question == "second question, corrected"
    assert len(by_id["D-2"].labels) == 2 and "D-3" not in by_id
    assert parsed.counts() == {"approved": 1, "rejected": 0, "needs_revision": 1}


def test_the_lawyers_edits_to_the_evidence_replace_the_proposed_evidence(tmp_path):
    path = str(tmp_path / "review.xlsx")
    review.export_review(drafts()[:1], path)
    fill(path, {2: {"decision": "approved", "reviewer": "Adv. Mala"}})
    book = load_workbook(path)
    evidence = book["Evidence"]
    evidence["C2"], evidence["D2"], evidence["E2"] = 7, 8, "the lawyer's own quote"
    evidence.append(["D-1", "clients/raja/case1", 9, 9, "second place", 1])
    book.save(path)
    labels = review.parse_review(path, reviewed_at=WHEN).questions[0].labels
    assert [(l.page_start, l.page_end, l.evidence_quote, l.grade) for l in labels] == [(7, 8, "the lawyer's own quote", 2), (9, 9, "second place", 1)]


@pytest.mark.parametrize("edit, fragment", [
    ({"decision": "maybe", "reviewer": "x"}, "decision must be"),
    ({"decision": "approved", "reviewer": ""}, "reviewer"),
    ({"decision": "approved", "reviewer": "x", "language": "klingon"}, "Input should be"),
    ({"decision": "approved", "reviewer": "x", "required_filters": "{not json"}, "JSON"),
    ({"decision": "rejected", "reviewer": "  "}, "reviewer"),
])
def test_a_bad_row_is_reported_by_row_without_leaking_its_text(tmp_path, edit, fragment):
    path = str(tmp_path / "review.xlsx")
    review.export_review([question(question_id="D-1")], path)
    fill(path, {2: edit})
    parsed = review.parse_review(path, reviewed_at=WHEN)
    assert parsed.questions == [] and len(parsed.errors) == 1
    assert parsed.errors[0].startswith("Questions row 2:") and fragment in parsed.errors[0]
    assert SECRET not in parsed.errors[0]


def test_approving_without_any_evidence_is_refused(tmp_path):
    path = str(tmp_path / "review.xlsx")
    review.export_review([question(question_id="D-1", labels=[])], path)
    fill(path, {2: {"decision": "approved", "reviewer": "Adv. Mala"}})
    parsed = review.parse_review(path, reviewed_at=WHEN)
    assert parsed.questions == [] and "needs relevance labels" in parsed.errors[0]
    fill(path, {2: {"acceptable_refusal": "TRUE"}})
    assert review.parse_review(path, reviewed_at=WHEN).counts()["approved"] == 1


def test_a_broken_evidence_row_is_reported_and_a_missing_column_is_refused(tmp_path):
    path = str(tmp_path / "review.xlsx")
    review.export_review([question(question_id="D-1")], path)
    book = load_workbook(path)
    book["Evidence"]["C2"] = "not a page"
    book.save(path)
    assert any("Evidence row 2" in e for e in review.parse_review(path, reviewed_at=WHEN).errors)
    book = load_workbook(path)
    book["Questions"]["K1"] = "verdict"
    book.save(path)
    with pytest.raises(ValueError, match="missing column"):
        review.parse_review(path)
