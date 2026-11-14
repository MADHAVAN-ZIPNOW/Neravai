"""Database tests for the assistant tables. They run only when TEST_DATABASE_URL points at a SCRATCH PostgreSQL
database, because they create and drop the tables there. They are skipped otherwise and were not run when this
code was written."""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.petition.db.case_models import Case, ChatMessage, GeneratedDocument
from app.petition.db.case_repository import CaseRepository
from app.petition.db.template_models import Template, TemplateBase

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


def template(session) -> Template:
    row = Template(template_name="tn_a", petition_type="divorce_contested_cruelty", jurisdiction="Tamil Nadu, India - Sub Court",
                   language="Tamil", version="1.0", status="draft", raw_template_json={}, created_by="tester")
    session.add(row)
    session.flush()
    return row


def test_a_user_sees_only_their_own_rows(session):
    repo = CaseRepository(session)
    case = repo.create_case("alice", {"facts": {}})
    chat = repo.create_chat("alice", case.id, "Mine")
    document = repo.add_document(Case(id=case.id, template_id=template(session).id, template_version="1.0"), "alice")
    assert repo.get_case("alice", case.id) is not None and repo.get_case("mallory", case.id) is None
    assert repo.get_chat("alice", chat.id) is not None and repo.get_chat("mallory", chat.id) is None
    assert repo.get_document("alice", document.id) is not None and repo.get_document("mallory", document.id) is None
    assert [c.id for c in repo.list_chats("alice")] == [chat.id] and repo.list_chats("mallory") == []


def test_messages_come_back_in_order_and_can_be_cleared(session):
    repo = CaseRepository(session)
    case = repo.create_case("alice", {})
    chat = repo.create_chat("alice", case.id, "t")
    for role, content in (("user", "one"), ("assistant", "two"), ("user", "three")):
        repo.add_message(chat.id, role, content)
    assert [m.content for m in repo.list_messages(chat.id)] == ["one", "two", "three"]
    repo.clear_messages(chat.id)
    assert repo.list_messages(chat.id) == []


def test_a_message_role_must_be_valid(session):
    repo = CaseRepository(session)
    chat = repo.create_chat("alice", repo.create_case("alice", {}).id, "t")
    session.add(ChatMessage(chat_session_id=chat.id, role="robot", content="x"))
    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize("bad", ["/var/legal_app/storage/generated/1/1.docx", r"C:x.docx", "../x.docx", "https://bucket/x.docx"])
def test_a_generated_document_path_must_be_relative(session, bad):
    repo = CaseRepository(session)
    case = repo.create_case("alice", {})
    session.add(GeneratedDocument(case_id=case.id, template_id=template(session).id, template_version="1.0",
                                  created_by="alice", file_path=bad))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_case_with_chats_cannot_be_deleted(session):
    repo = CaseRepository(session)
    case = repo.create_case("alice", {})
    repo.create_chat("alice", case.id, "t")
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM cases WHERE id = :id"), {"id": case.id})


def test_case_status_must_be_known(session):
    session.add(Case(user_id="alice", status="invented", case_data={}))
    with pytest.raises(IntegrityError):
        session.flush()
