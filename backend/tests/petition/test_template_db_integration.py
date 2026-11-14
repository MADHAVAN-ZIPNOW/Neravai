"""Database tests. They run only when TEST_DATABASE_URL points at a SCRATCH PostgreSQL database, because they
create and drop the template tables there. They are skipped otherwise, and they were not run when this code was
written."""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.petition.db.template_models import Template, TemplateBase, TemplateCondition, TemplateSection
from app.petition.db.template_selection_repository import TemplateSelectionRepository

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"),
                                reason="needs a scratch PostgreSQL database in TEST_DATABASE_URL")


@pytest.fixture
def session():
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    TemplateBase.metadata.drop_all(engine)
    TemplateBase.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    TemplateBase.metadata.drop_all(engine)


def make(name="tn_a", version="1.0", status="draft", petition_type="divorce_contested_cruelty", language="Tamil",
         jurisdiction="Tamil Nadu, India - Sub Court", file_path=None, approved_by=None) -> Template:
    return Template(template_name=name, petition_type=petition_type, jurisdiction=jurisdiction, language=language,
                    version=version, status=status, raw_template_json={}, created_by="tester", file_path=file_path,
                    approved_by=approved_by)


def test_name_and_version_must_be_unique(session):
    session.add_all([make(), make()])
    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize("bad", ["/etc/passwd", "C:\\x.docx", "../x.docx", "a\\b.docx", "https://bucket/x.docx"])
def test_the_database_refuses_a_non_relative_file_path(session, bad):
    session.add(make(file_path=bad))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_relative_file_path_is_accepted(session):
    session.add(make(file_path="templates/tn_a/v1.0/tn_a_v1.0.docx"))
    session.flush()


def test_approved_by_is_required_exactly_when_the_status_is_approved(session):
    session.add(make(status="approved"))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    session.add(make(status="approved", approved_by="lawyer"))
    session.flush()


def test_a_condition_cannot_include_and_exclude_the_same_section(session):
    template = make()
    session.add(template)
    session.flush()
    session.add(TemplateSection(template_id=template.id, section_id="s1", section_name="S", section_order=1,
                                section_type="fixed_legal_text", is_required=True))
    session.flush()
    session.add(TemplateCondition(template_id=template.id, condition_key="k", condition_operator="equals",
                                  condition_value=True, include_section_id="s1", exclude_section_id="s1"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_template_with_children_cannot_be_deleted(session):
    template = make()
    session.add(template)
    session.flush()
    session.add(TemplateSection(template_id=template.id, section_id="s1", section_name="S", section_order=1,
                                section_type="fixed_legal_text", is_required=True))
    session.flush()
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM templates WHERE id = :id"), {"id": template.id})


def test_the_selection_query_finds_templates_by_petition_type(session):
    session.add_all([make("tn_a", "1.0"), make("tn_b", "1.1", petition_type="maintenance")])
    session.flush()
    repository = TemplateSelectionRepository(session)
    assert [r.template_name for r in repository.find_by_petition_type("divorce_contested_cruelty")] == ["tn_a"]
    assert repository.find_by_petition_type("x' OR '1'='1") == []
    assert repository.get_record(10 ** 9) is None


def test_only_approved_petition_types_are_listed(session):
    session.add_all([make("tn_a", status="approved", approved_by="lawyer"), make("tn_b", petition_type="maintenance")])
    session.flush()
    assert TemplateSelectionRepository(session).list_approved_petition_types() == ["divorce_contested_cruelty"]
