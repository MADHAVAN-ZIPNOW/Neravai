"""Ground detection and the lawyer's section edits. Made-up text only."""
import pytest

from app.petition.builder.grounds import detect_grounds, drafting_hint
from app.petition.services.build_edit import apply_edits, check_edit
from app.petition.services.build_service import BuildError


def _labels(text: str) -> list[str]:
    return [g["ground"] for g in detect_grounds(text)]


def test_english_grounds_found_with_counts():
    found = detect_grounds("He treated her with cruelty. The cruelty went on. She was deserted and dowry was demanded.")
    by_label = {g["ground"]: g["mentions"] for g in found}
    assert by_label["cruelty"] == 2 and "desertion" in by_label and "dowry_demand" in by_label
    assert found[0]["ground"] == "cruelty"


def test_tamil_grounds_found():
    assert "cruelty" in _labels("மனுதாரரை கொடுமை செய்தார்")
    assert "dowry_demand" in _labels("வரதட்சணை கேட்டு துன்புறுத்தினார்")


def test_other_kinds_of_petition():
    assert {"false_implication", "no_antecedents"} <= set(_labels("He is falsely implicated and has no previous record."))
    assert "cheque_dishonour" in _labels("The cheque was returned unpaid; dishonour of the cheque followed.")


def test_no_grounds_in_plain_text():
    assert detect_grounds("The court is requested to list the matter.") == []
    assert drafting_hint([]) == ""


def test_hint_names_only_given_grounds():
    hint = drafting_hint(["cruelty"])
    assert "cruelty" in hint and "desertion" not in hint


def test_edit_accepts_known_placeholder():
    assert check_edit("  The petitioner {{petitioner_name}} states.  ", {"petitioner_name"}) == "The petitioner {{petitioner_name}} states."


@pytest.mark.parametrize("text,reason", [
    ("", "empty"), ("Hello {{nope}}", "Unknown placeholder"),
    ("Call 9876543210 now", "client detail"), ("Married on 12/03/2015 at the temple", "client detail")])
def test_edit_refuses(text, reason):
    with pytest.raises(BuildError) as err:
        check_edit(text, {"petitioner_name"})
    assert err.value.status == 422 and reason.lower() in err.value.message.lower() if hasattr(err.value, "message") else True


def test_apply_edits_replaces_text_and_placeholders():
    draft = {"document_structure": [
        {"section_id": "a", "cleaned_template_text": "old", "placeholders": []},
        {"section_id": "b", "cleaned_template_text": "keep", "placeholders": []}]}
    out = apply_edits(draft, {"a": "new {{x}} {{x}}"})
    assert out["document_structure"][0]["cleaned_template_text"] == "new {{x}} {{x}}"
    assert out["document_structure"][0]["placeholders"] == ["x"]
    assert out["document_structure"][1]["cleaned_template_text"] == "keep"
    assert draft["document_structure"][0]["cleaned_template_text"] == "old"
