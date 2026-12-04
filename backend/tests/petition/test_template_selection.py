import logging

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.template_select_schema import SelectRequest
from app.petition.services import template_selection_service as service_module
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, InvalidPetitionType,
                                           normalize_jurisdiction, normalize_language, normalize_petition_type)
from app.petition.services.template_selection_service import TemplateSelectionService, TemplateSelectionUnavailable, version_key
from tests.petition.fakes import FakeSelectionRepo, rec
from tests.petition.fakes import uid


def run(records, petition_type="divorce_contested_cruelty", jurisdiction="Tamil Nadu", language="tamil"):
    request = SelectRequest(petition_type=petition_type, jurisdiction=jurisdiction, language=language)
    return TemplateSelectionService(FakeSelectionRepo(records)).select(request, "alice")


# 1 exact match
def test_exact_match_returns_the_template_in_the_documented_shape():
    out = run([rec(template_id=1)])
    assert out.status == "template_selected" and out.match_level == "exact"
    assert out.model_dump(exclude_none=True)["template"] == {
        "template_id": uid(1), "template_name": "tn_divorce_contested_13_1_ia_tamil", "version": "1.2",
        "jurisdiction": "Tamil Nadu, India - Sub Court", "language": "Tamil",
        "file_path": "templates/tn_divorce_contested_13_1_ia_tamil/v1.2/tn_divorce_contested_13_1_ia_tamil_v1.2.docx"}


# 2 state-level fallback
def test_state_fallback_when_the_court_differs():
    out = run([rec(jurisdiction="Tamil Nadu, India - District Court")])
    assert out.status == "template_selected" and out.match_level == "state_fallback"


# 3 language fallback
def test_language_fallback_when_the_state_differs():
    out = run([rec(jurisdiction="Kerala, India - Sub Court")])
    assert out.status == "template_selected" and out.match_level == "language_fallback"


# 4 petition-type fallback
def test_petition_type_fallback_when_state_and_language_differ():
    out = run([rec(jurisdiction="Kerala, India - Sub Court", language="English")])
    assert out.status == "template_selected" and out.match_level == "type_fallback"


def test_a_better_level_wins_over_a_looser_one():
    out = run([rec(1, "kerala_tpl", jurisdiction="Kerala, India - Sub Court"), rec(2, "tn_exact")])
    assert out.template.template_id == uid(2) and out.match_level == "exact"


# 5 no match
def test_no_matching_template_uses_the_documented_answer():
    assert run([]).model_dump(exclude_none=True) == {
        "status": "template_not_found", "message": "No approved template matches the request",
        "available_templates": []}
    assert run([rec(petition_type="bail")]).status == "template_not_found"


# 6 multiple matches
def test_several_templates_are_returned_for_the_lawyer_to_choose():
    out = run([rec(1, "tn_a", "1.0"), rec(2, "tn_b", "1.3")])
    assert out.status == "multiple_templates_found"
    assert [t.template_id for t in out.templates] == [uid(2), uid(1)]  # newest version first


def test_only_the_newest_version_of_one_template_is_offered():
    out = run([rec(1, version="1.1"), rec(2, version="1.2")])
    assert out.status == "template_selected" and out.template.version == "1.2"


def test_older_versions_are_listed_when_latest_only_is_off(monkeypatch):
    monkeypatch.setattr(service_module, "LATEST_VERSION_ONLY", False)
    out = run([rec(1, version="1.1"), rec(2, version="1.2")])
    assert out.status == "multiple_templates_found" and [t.version for t in out.templates] == ["1.2", "1.1"]


def test_versions_sort_as_numbers_not_text():
    assert version_key("1.10") > version_key("1.9") and version_key("2.0.1") > version_key("2.0")


# 7 draft rejection
@pytest.mark.parametrize("status", ["draft", "ready_for_legal_review"])
def test_unapproved_templates_are_never_selected(status):
    out = run([rec(status=status)])
    assert out.model_dump(exclude_none=True) == {
        "status": "template_not_approved", "message": "The matching template is not approved for production use"}


def test_an_approved_template_wins_over_a_draft():
    out = run([rec(1, "tn_draft", "2.0", status="draft"), rec(2, "tn_live", "1.0")])
    assert out.status == "template_selected" and out.template.template_id == uid(2)


# 8-10 bad input
def test_invalid_jurisdiction_is_rejected():
    with pytest.raises(InvalidJurisdiction):
        run([rec()], jurisdiction="Atlantis")


def test_invalid_language_is_rejected():
    with pytest.raises(InvalidLanguage):
        run([rec()], language="klingon")


def test_missing_petition_type_is_rejected_by_the_schema():
    with pytest.raises(ValidationError):
        SelectRequest(jurisdiction="Tamil Nadu", language="tamil")
    with pytest.raises(ValidationError):
        SelectRequest(petition_type="   ", jurisdiction="Tamil Nadu", language="tamil")


def test_petition_type_must_look_like_a_code():
    with pytest.raises(InvalidPetitionType):
        normalize_petition_type("divorce'; DROP TABLE templates;--")


def test_input_is_normalised():
    assert normalize_jurisdiction("Tamil Nadu") == "Tamil Nadu, India - Sub Court"
    assert normalize_jurisdiction("  tamil   nadu ") == "Tamil Nadu, India - Sub Court"
    assert normalize_jurisdiction("Tamil Nadu, India - District Court") == "Tamil Nadu, India - District Court"
    assert normalize_language("tamil") == "Tamil" and normalize_language("ENGLISH") == "English"


# 14 database error
def test_a_database_error_becomes_a_service_unavailable_error():
    error = OperationalError("SELECT 1", {}, Exception("connection refused for user secret"))
    request = SelectRequest(petition_type="divorce_contested_cruelty", jurisdiction="Tamil Nadu", language="tamil")
    with pytest.raises(TemplateSelectionUnavailable) as caught:
        TemplateSelectionService(FakeSelectionRepo(error=error)).select(request, "alice")
    assert "secret" not in str(caught.value)


# security: parameterised SQL and logging
def test_the_query_sends_the_petition_type_as_a_bound_parameter():
    hostile = "x' OR '1'='1"
    compiled = TemplateSelectionRepository.build_query(hostile).compile(dialect=postgresql.dialect())
    assert hostile not in str(compiled) and "%(petition_type_1)s" in str(compiled)
    assert compiled.params["petition_type_1"] == hostile


def test_selection_is_logged_without_case_details(caplog):
    with caplog.at_level(logging.INFO, logger="app.template_selection"):
        request = SelectRequest(petition_type="divorce_contested_cruelty", jurisdiction="Tamil Nadu",
                                language="tamil", legal_ground="the client Ravi Kumar was beaten")
        TemplateSelectionService(FakeSelectionRepo([rec()])).select(request, "alice")
    text = caplog.text
    assert "match_level=exact" in text and "user=alice" in text and "1:1.2" in text
    assert "Ravi" not in text and "beaten" not in text and "file_path" not in text
