"""Endpoint functions are called directly (the service layer is real, the database is a fake)."""
import pytest
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasicCredentials
from sqlalchemy.exc import OperationalError

from app.petition.api import template_download, templates as templates_api
from app.api.auth import current_user
from app.petition.api.template_deps import require_template_reader
from app.petition.schemas.template_select_schema import ClassifyRequest, SelectRequest
from app.petition.services.local_template_storage import LocalTemplateStorage
from tests.petition.fakes import FakeSelectionRepo, rec
from tests.petition.fakes import uid

ADMIN = {"username": "root", "role": "admin"}
UPLOADER = {"username": "lena", "role": "uploader"}
VIEWER = {"username": "vic", "role": "viewer"}
NAME, VERSION = "tn_divorce_contested_13_1_ia_tamil", "1.2"


def use_repo(monkeypatch, *records, error=None):
    repo = FakeSelectionRepo(records, error)
    monkeypatch.setattr(templates_api, "TemplateSelectionRepository", lambda session: repo)
    monkeypatch.setattr(template_download, "TemplateSelectionRepository", lambda session: repo)
    return repo


def select(monkeypatch, *records, error=None, **fields):
    use_repo(monkeypatch, *records, error=error)
    body = {"petition_type": "divorce_contested_cruelty", "jurisdiction": "Tamil Nadu", "language": "tamil", **fields}
    return templates_api.select_template(SelectRequest(**body), session=object(), user=VIEWER)


def stored_file(storage_root, docx_bytes):
    relative = LocalTemplateStorage().save_template_file(docx_bytes, NAME, VERSION)
    return relative


# select endpoint
def test_select_endpoint_returns_the_documented_answers(monkeypatch):
    out = select(monkeypatch, rec()).model_dump(exclude_none=True)
    assert out["status"] == "template_selected" and out["template"]["template_id"] == uid(1)
    assert select(monkeypatch).model_dump(exclude_none=True)["status"] == "template_not_found"


def test_select_endpoint_rejects_bad_jurisdiction_and_language(monkeypatch):
    for field, value in (("jurisdiction", "Atlantis"), ("language", "klingon")):
        with pytest.raises(HTTPException) as caught:
            select(monkeypatch, rec(), **{field: value})
        assert caught.value.status_code == 422


def test_select_endpoint_hides_database_errors(monkeypatch):
    error = OperationalError("SELECT 1", {}, Exception("password=hunter2"))
    with pytest.raises(HTTPException) as caught:
        select(monkeypatch, error=error)
    assert caught.value.status_code == 503 and "hunter2" not in str(caught.value.detail)


# authentication and roles
def test_download_without_credentials_is_unauthorised():
    with pytest.raises(HTTPException) as caught:
        current_user(None)
    assert caught.value.status_code == 401


def test_download_with_wrong_password_is_unauthorised():
    with pytest.raises(HTTPException) as caught:
        current_user(HTTPBasicCredentials(username="admin", password="wrong"))
    assert caught.value.status_code == 401


def test_viewers_cannot_download():
    with pytest.raises(HTTPException) as caught:
        require_template_reader(VIEWER)
    assert caught.value.status_code == 403
    assert require_template_reader(ADMIN) is ADMIN and require_template_reader(UPLOADER) is UPLOADER


# 15 authenticated download
def test_authenticated_download_streams_the_private_file(monkeypatch, storage_root, docx_bytes):
    use_repo(monkeypatch, rec(file_path=stored_file(storage_root, docx_bytes)))
    response = template_download.download_template(uid(1), session=object(), user=UPLOADER)
    assert isinstance(response, FileResponse)
    assert str(response.path).endswith(f"{NAME}_v{VERSION}.docx")
    assert 'filename="tn_divorce_contested_13_1_ia_tamil_v1.2.docx"' in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store" and response.headers["x-content-type-options"] == "nosniff"
    assert response.media_type.endswith("wordprocessingml.document")


def test_download_filename_never_comes_from_the_stored_path(monkeypatch, storage_root, docx_bytes):
    use_repo(monkeypatch, rec(file_path=stored_file(storage_root, docx_bytes)))
    assert "templates/" not in template_download.download_template(uid(1), session=object(), user=ADMIN).headers[
        "content-disposition"]


# 16 unauthorised download (role and status rules)
def test_only_admins_may_download_unapproved_templates(monkeypatch, storage_root, docx_bytes):
    use_repo(monkeypatch, rec(status="draft", file_path=stored_file(storage_root, docx_bytes)))
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(uid(1), session=object(), user=UPLOADER)
    assert caught.value.status_code == 403
    assert isinstance(template_download.download_template(uid(1), session=object(), user=ADMIN), FileResponse)


def test_download_unknown_template_is_404(monkeypatch, storage_root):
    use_repo(monkeypatch)
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(99, session=object(), user=ADMIN)
    assert caught.value.status_code == 404


# 12 file not found
def test_download_with_no_file_on_disk_is_404(monkeypatch, storage_root):
    use_repo(monkeypatch, rec())
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(uid(1), session=object(), user=ADMIN)
    assert caught.value.status_code == 404 and caught.value.detail == "Template file not found"


def test_download_of_a_template_without_a_path_is_404(monkeypatch, storage_root):
    use_repo(monkeypatch, rec(file_path=""))
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(uid(1), session=object(), user=ADMIN)
    assert caught.value.status_code == 404


# 11 and 13 a bad stored path is never served
@pytest.mark.parametrize("bad_path", ["../../etc/passwd", "/etc/passwd", "templates/../../etc/passwd"])
def test_download_refuses_a_stored_path_that_escapes_the_root(monkeypatch, storage_root, bad_path):
    use_repo(monkeypatch, rec(file_path=bad_path))
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(uid(1), session=object(), user=ADMIN)
    assert caught.value.status_code == 500 and "etc" not in str(caught.value.detail)


# 14 database error
def test_download_hides_database_errors(monkeypatch, storage_root):
    use_repo(monkeypatch, error=OperationalError("SELECT 1", {}, Exception("secret dsn")))
    with pytest.raises(HTTPException) as caught:
        template_download.download_template(uid(1), session=object(), user=ADMIN)
    assert caught.value.status_code == 503 and "secret" not in str(caught.value.detail)


def test_no_static_mount_serves_the_storage_folder():
    import inspect
    source = inspect.getsource(template_download) + inspect.getsource(templates_api)
    assert "StaticFiles" not in source and "mount(" not in source


# classify endpoint
def test_classify_endpoint_uses_approved_petition_types_as_categories(monkeypatch):
    use_repo(monkeypatch, rec())
    out = templates_api.classify_request(ClassifyRequest(lawyer_request="Prepare a contested divorce petition for "
                                                         "cruelty in Tamil Nadu, in Tamil."),
                                         session=object(), user=VIEWER)
    assert out.status == "template_match" and out.selected_category == "divorce_contested_cruelty"


def test_classify_endpoint_hides_database_errors(monkeypatch):
    use_repo(monkeypatch, error=OperationalError("SELECT 1", {}, Exception("secret")))
    with pytest.raises(HTTPException) as caught:
        templates_api.classify_request(ClassifyRequest(lawyer_request="Prepare a maintenance petition."),
                                       session=object(), user=VIEWER)
    assert caught.value.status_code == 503
