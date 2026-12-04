"""Upload flow with real local files and a fake database transaction."""
import copy
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.petition.fakes import uid
from app.petition.schemas.template_schema import TemplateDocument
from app.petition.services import template_service as svc
from app.petition.services.local_template_storage import DocxInvalid, LocalTemplateStorage
from tests.conftest import make_docx

RAW = json.loads((Path(__file__).parent / "fixtures" / "divorce-template-v1.2.json").read_text(encoding="utf-8"))
DOC = TemplateDocument.model_validate(RAW)
KEY = ("tn_divorce_contested_13_1_ia_tamil", "1.2")
REL = "templates/tn_divorce_contested_13_1_ia_tamil/v1.2/tn_divorce_contested_13_1_ia_tamil_v1.2.docx"


class Row:
    def __init__(self, **values):
        self.__dict__.update(values)


class FakeSession:
    def __init__(self):
        self.events = []

    @contextmanager
    def begin(self):
        try:
            yield
            self.events.append("commit")
        except BaseException:
            self.events.append("rollback")
            raise


class FakeRepo:
    store: dict = {}
    audit_error: Exception | None = None
    seen: dict = {}

    def __init__(self, session):
        self.session = session

    def find_for_update(self, name, version):
        return FakeRepo.store.get((name, version))

    def insert_template(self, doc, raw, actor, normalized):
        FakeRepo.seen = normalized
        row = Row(id=uid(7), file_path=None, status=doc.template_metadata.status, raw_template_json=raw)
        FakeRepo.store[(doc.template_metadata.template_name, doc.template_metadata.version)] = row
        return row

    def update_template(self, row, doc, raw, normalized):
        FakeRepo.seen = normalized
        return row

    def delete_children(self, template_id):
        self.session.events.append("delete_children")

    def add_children(self, template_id, doc):
        return {"sections": len(doc.document_structure), "fields": len(doc.template_fields), "conditions": 0,
                "ai_rules": 0}

    def add_audit(self, template_id, action, actor, old, new):
        if FakeRepo.audit_error:
            raise FakeRepo.audit_error
        self.session.events.append("audit:" + action)
        self.session.audit = (old, new)


@pytest.fixture(autouse=True)
def fake_database(monkeypatch):
    FakeRepo.store, FakeRepo.audit_error, FakeRepo.seen = {}, None, {}
    monkeypatch.setattr(svc, "TemplateRepository", FakeRepo)


def save(document=DOC, docx=None, allow_update=False, session=None):
    session = session or FakeSession()
    docx = make_docx() if docx is None else docx
    return svc.save_template(session, document, RAW, docx, "admin", allow_update, LocalTemplateStorage()), session


def test_create_stores_the_file_locally_and_only_the_relative_path(storage_root):
    result, session = save()
    assert result.action == "create" and result.file_path == REL and not result.file_path.startswith("/")
    assert (storage_root.parent / REL).is_file()
    assert session.events == ["audit:create", "commit"] and session.audit[1]["file_path"] == REL


def test_selection_values_are_stored_in_normalised_form(storage_root):
    save()
    assert FakeRepo.seen == {"petition_type": "divorce_contested_cruelty",
                             "jurisdiction": "Tamil Nadu, India - Sub Court", "language": "Tamil"}


def test_duplicate_name_and_version_is_a_conflict_and_writes_no_file(storage_root):
    FakeRepo.store[KEY] = Row(id=uid(7), status="draft", file_path=None, raw_template_json={})
    with pytest.raises(svc.TemplateConflict):
        save()
    assert list(storage_root.rglob("*.docx")) == []


def test_allow_update_replaces_children_and_the_file(storage_root):
    save()
    old = (storage_root.parent / REL).read_bytes()
    new = make_docx({"extra.txt": "v2"})
    result, session = save(docx=new, allow_update=True)
    assert result.action == "update" and "delete_children" in session.events
    assert (storage_root.parent / REL).read_bytes() == new != old
    assert not list(storage_root.rglob("*.bak")) and session.audit[0]["file_path"] == REL


def test_approved_template_is_locked(storage_root):
    FakeRepo.store[KEY] = Row(id=uid(7), status="approved", file_path=REL, raw_template_json={})
    with pytest.raises(svc.TemplateLocked):
        save(allow_update=True)


def test_failure_after_the_file_is_in_place_removes_a_new_file(storage_root):
    FakeRepo.audit_error = RuntimeError("audit insert failed")
    session = FakeSession()
    with pytest.raises(RuntimeError):
        save(session=session)
    assert session.events[-1] == "rollback" and list(storage_root.rglob("*.docx")) == []
    assert list(storage_root.rglob("*.part")) == []


def test_failure_after_the_file_is_in_place_restores_the_old_file(storage_root):
    save()
    old = (storage_root.parent / REL).read_bytes()
    FakeRepo.audit_error = RuntimeError("audit insert failed")
    with pytest.raises(RuntimeError):
        save(docx=make_docx({"extra.txt": "v2"}), allow_update=True)
    assert (storage_root.parent / REL).read_bytes() == old and not list(storage_root.rglob("*.bak"))


def test_a_bad_docx_is_refused_before_any_write(storage_root):
    session = FakeSession()
    with pytest.raises(DocxInvalid):
        svc.save_template(session, DOC, RAW, b"not a zip", "admin", False, LocalTemplateStorage())
    assert session.events == []


def test_creating_without_a_docx_is_refused(storage_root):
    session = FakeSession()
    with pytest.raises(DocxInvalid):
        svc.save_template(session, DOC, RAW, None, "admin", False, LocalTemplateStorage())
    assert session.events == ["rollback"]


def test_a_template_that_cannot_be_selected_is_refused(storage_root):
    bad = copy.deepcopy(RAW)
    bad["template_metadata"]["language"] = "Klingon"
    session = FakeSession()
    with pytest.raises(svc.TemplateInvalid):
        svc.save_template(session, TemplateDocument.model_validate(bad), bad, make_docx(), "admin", False,
                          LocalTemplateStorage())
    assert session.events == [] and list(storage_root.rglob("*.docx")) == []


def test_a_template_that_fails_validation_never_opens_a_transaction(storage_root):
    bad = copy.deepcopy(RAW)
    bad["conditional_logic"][0]["exclude_section_id"] = bad["conditional_logic"][0]["include_section_id"]
    session = FakeSession()
    with pytest.raises(svc.TemplateInvalid):
        svc.save_template(session, TemplateDocument.model_validate(bad), bad, make_docx(), "admin", False,
                          LocalTemplateStorage())
    assert session.events == []
