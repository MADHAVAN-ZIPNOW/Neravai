"""Claude's fixes to a template's own wording become a new draft version only if code accepts them (invented text)."""
from app.petition.services.template_fixes import _newer, _next_version, accepted

OLD = "IV. மனுதாரர்கள் இருவரும் இதற்கு முன்பு {{court_city}} நீதிமன்றத்திலும் மனு தாக்கல் செய்யவில்லை"
VALUES = {"petitioner_name": "Meenakshi", "petitioner_address": "5 Gandhi Street, Vellore", "marriage_date": "2016-06-10"}


def test_a_wording_fix_with_the_same_blanks_is_accepted():
    assert accepted(OLD, "IV. மனுதாரர் இதற்கு முன்பு {{court_city}} நீதிமன்றத்திலும் மனு எதுவும் தாக்கல் செய்யவில்லை", VALUES)


def test_a_fix_that_changes_blanks_adds_a_number_or_a_case_fact_is_refused():
    assert not accepted(OLD, "IV. மனுதாரர் இதற்கு முன்பு நீதிமன்றத்திலும் மனு தாக்கல் செய்யவில்லை", VALUES)  # blank lost
    assert not accepted(OLD, OLD + " {{marriage_date}}", VALUES)  # blank added
    assert not accepted(OLD, OLD.replace("IV.", "IV. 2016"), VALUES)  # new number
    assert not accepted(OLD, OLD.replace("மனுதாரர்கள்", "Meenakshi"), VALUES)  # the client's name
    assert not accepted(OLD, OLD, VALUES) and not accepted(OLD, "x {{court_city}}", VALUES)  # no change / not a correction


def test_versions():
    assert _next_version("1.2", {"1.2"}) == "1.3" and _next_version("1.2", {"1.2", "1.3"}) == "1.4"
    assert _newer("1.10", "1.9") and not _newer("1.2", "1.2")
