"""Ten petitions built together from an empty database all start as 'new template'. Once one is saved, the others must be
compared with it again at review and save time, so they become a duplicate, a new version or a new variant of it."""
from types import SimpleNamespace

import pytest

from app.petition.builder.match import Candidate
from app.petition.db.build_repository import BuildRepository
from app.petition.services import build_save
from app.petition.services.build_service import BuildError

STANDARD = ["The marriage between the parties was solemnized according to Hindu rites and customs and this Hon'ble Court has jurisdiction.",
            "The petitioner has not filed any similar petition before any court of law earlier in this matter.",
            "The petitioner has paid the court fee on this petition as required by the law that is now in force."]
SECTIONS = [("clause_1", STANDARD[0]), ("clause_2", STANDARD[1]), ("clause_3", STANDARD[2])]


def row(sections=SECTIONS, decisions=None):
    draft = {"document_structure": [{"section_id": i, "cleaned_template_text": t} for i, t in sections]}
    report = {"identity": {"petition_type": "divorce_contested", "petition_type_confidence": 0.9, "language": "english",
                           "jurisdiction": "Tamil Nadu, India - Family Court"},
              "match": {"decision": "new_template"}}  # what was worked out when the build was made, against an empty database
    return SimpleNamespace(report=report, decisions=decisions or {}, draft_json=draft)


@pytest.fixture()
def stored(monkeypatch):
    holder = {"candidates": [], "names": set()}
    monkeypatch.setattr(BuildRepository, "candidates", lambda self, kind, language: holder["candidates"])
    monkeypatch.setattr(BuildRepository, "existing_names", lambda self: holder["names"])
    return holder


def test_with_nothing_stored_it_is_a_new_template(stored):
    assert build_save.final_identity(None, row())["decision"] == "new_template"


def test_after_one_is_saved_an_identical_one_is_a_duplicate_and_cannot_be_saved_unchanged(stored):
    stored["candidates"] = [Candidate(1, "tn_divorce_contested_english", "1.0", None, SECTIONS)]
    stored["names"] = {"tn_divorce_contested_english"}
    assert build_save.fresh_match(None, row())["decision"] == "duplicate"
    with pytest.raises(BuildError) as caught:
        build_save.final_identity(None, row())
    assert caught.value.status == 409 and "identical" in caught.value.message


def test_a_nearly_identical_one_is_suggested_as_the_next_version_of_what_was_saved(stored):
    stored["candidates"] = [Candidate(1, "tn_divorce_contested_english", "1.0", None, SECTIONS)]
    stored["names"] = {"tn_divorce_contested_english"}
    changed = SECTIONS[:2] + [("clause_3", STANDARD[2].replace("required", "mandated"))]  # one word differs
    final = build_save.final_identity(None, row(changed))
    assert final["decision"] == "new_version" and final["name"] == "tn_divorce_contested_english" and final["version"] == "1.1"


def test_a_different_wording_is_suggested_as_a_new_variant_named_apart(stored):
    other = [("clause_1", "Entirely different standard wording about residence and territorial jurisdiction of the court in this case."),
             ("clause_2", "A second unrelated clause that says nothing like the stored template does about any of these matters.")]
    stored["candidates"] = [Candidate(1, "tn_divorce_contested_english", "1.0", None, SECTIONS)]
    stored["names"] = {"tn_divorce_contested_english"}
    match = build_save.fresh_match(None, row(other))
    assert match["decision"] in ("new_template", "new_variant")
    final = build_save.final_identity(None, row(other))
    assert final["name"] != "tn_divorce_contested_english"  # never reuses the stored name for a different template


def test_the_lawyers_own_choice_still_wins_over_the_suggestion(stored):
    stored["candidates"] = [Candidate(1, "tn_divorce_contested_english", "1.0", None, SECTIONS)]
    stored["names"] = {"tn_divorce_contested_english"}
    final = build_save.final_identity(None, row(decisions={"decision": "new_variant", "variant_label": "short form"}))
    assert final["decision"] == "new_variant" and "short_form" in final["name"]
