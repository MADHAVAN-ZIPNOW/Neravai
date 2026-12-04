"""Endpoint functions are called directly; the services run on the in-memory fakes."""
import pytest
from fastapi import HTTPException
from fastapi.responses import FileResponse

from app.petition.api import assistant_deps, cases, chats
from app.api.auth import current_user, require_upload
from app.petition.schemas.chat_schema import CaseEditRequest, CreateChatRequest, SelectTemplateRequest, SendMessageRequest
from app.petition.services.generated_storage import GeneratedStorage
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmUnavailable
from tests.petition.assistant_helpers import FakeCaseRepo, FakePetitionLlm, FakeSession, complete_case_data, definition, facts, rec, wire
from tests.petition.fakes import uid
from tests.petition.test_chat_flow import CRUELTY

ALICE = {"username": "alice", "role": "uploader"}
MALLORY = {"username": "mallory", "role": "uploader"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    session = wire(monkeypatch, FakeSession([rec(1, status="approved")], {uid(1): definition("approved", template_id=1)}))
    return session


def status_of(call):
    try:
        call()
    except HTTPException as exc:
        return exc.status_code, str(exc.detail)
    return 200, ""


def new_chat(session, user=ALICE):
    return chats.create_chat(CreateChatRequest(title=None), session, user)


# authentication
def test_missing_or_wrong_credentials_are_unauthorised():
    from fastapi.security import HTTPBasicCredentials
    assert status_of(lambda: current_user(None))[0] == 401
    assert status_of(lambda: current_user(HTTPBasicCredentials(username="admin", password="wrong")))[0] == 401


def test_viewers_cannot_use_the_assistant():
    assert status_of(lambda: require_upload({"username": "v", "role": "viewer"}))[0] == 403
    assert require_upload(ALICE) is ALICE


# 1, 2 model status
def test_model_status_is_passed_to_the_screen():
    class Up:
        def status(self):
            return {"reachable": True, "model": "claude-opus-5-5", "model_ready": True, "message": "ready"}

    class Down:
        def status(self):
            return {"reachable": False, "model": "claude-opus-5-5", "model_ready": False, "message": "Claude is not connected"}
    assert chats.model_status(Up(), ALICE).model_ready is True
    assert chats.model_status(Down(), ALICE).reachable is False


def test_a_stopped_model_gives_a_clear_503(world):
    chat = new_chat(world)
    code, detail = status_of(lambda: chats.send_message(chat.id, SendMessageRequest(content="hello"), world,
                                                        FakePetitionLlm(error=PetitionLlmUnavailable("Claude is not connected")), ALICE))
    assert code == 503 and "Claude is not connected" in detail


def test_an_unusable_model_answer_gives_a_safe_502(world):
    chat = new_chat(world)
    code, detail = status_of(lambda: chats.send_message(chat.id, SendMessageRequest(content="hello"), world,
                                                        FakePetitionLlm(error=PetitionLlmBadResponse("The model did not return usable facts. Please rephrase and try again.")), ALICE))
    assert code == 502 and "rephrase" in detail


# chat endpoints
def test_chat_endpoints_work_end_to_end(world):
    chat = new_chat(world)
    reply = chats.send_message(chat.id, SendMessageRequest(content="I need a divorce"), world, FakePetitionLlm(facts(**CRUELTY)), ALICE)
    assert reply.case.template.template_id == uid(1)
    detail = chats.get_chat(chat.id, world, ALICE)
    assert len(detail.messages) == 2 and detail.case.id == chat.case_id
    assert [c.id for c in chats.list_chats(world, ALICE)] == [chat.id]
    chats.clear_chat(chat.id, world, ALICE)
    assert chats.get_chat(chat.id, world, ALICE).messages == []


def test_another_users_chat_is_a_404(world):
    chat = new_chat(world)
    assert status_of(lambda: chats.get_chat(chat.id, world, MALLORY)) == (404, "Not found")
    assert status_of(lambda: chats.send_message(chat.id, SendMessageRequest(content="x"), world, FakePetitionLlm(facts()), MALLORY))[0] == 404
    assert status_of(lambda: chats.clear_chat(chat.id, world, MALLORY))[0] == 404


def test_message_text_is_validated():
    for bad in ("", "   ", "x" * 8001):
        with pytest.raises(Exception):
            SendMessageRequest(content=bad)


# case endpoints
def test_edit_select_and_generate_errors_are_clear(world):
    chat = new_chat(world)
    assert status_of(lambda: cases.generate(chat.case_id, world, ALICE)) == (409, "Choose a template first")
    chats.send_message(chat.id, SendMessageRequest(content="x"), world, FakePetitionLlm(facts(**CRUELTY)), ALICE)
    code, detail = status_of(lambda: cases.generate(chat.case_id, world, ALICE))
    assert code == 422 and detail.startswith("Required details are missing: ") and "court_city" in detail
    code, detail = status_of(lambda: cases.edit_case(chat.case_id, CaseEditRequest(changes={"zzz": 1}), world, ALICE))
    assert code == 422 and "zzz: unknown field" in detail
    assert status_of(lambda: cases.select_template(chat.case_id, SelectTemplateRequest(template_id=uid(99)), world, ALICE))[0] == 422
    assert status_of(lambda: cases.edit_case(chat.case_id, CaseEditRequest(changes={"court_city": "X"}), world, MALLORY))[0] == 404


# 18 generation and 15 authenticated download, 20 other user
def test_generate_then_download(world, monkeypatch, storage_root):
    from app.petition.services.local_template_storage import LocalTemplateStorage
    from tests.petition.assistant_helpers import docx_template
    path = LocalTemplateStorage().save_template_file(docx_template(), "tn_divorce_contested_13_1_ia_tamil", "1.2")
    world.definitions[1] = definition("approved", path, 1)
    case = FakeCaseRepo(world).create_case("alice", complete_case_data())
    case.template_id, case.template_version = 1, "1.2"
    response = cases.generate(case.id, world, ALICE)
    assert response.status == "draft" and response.download_url.endswith(f"/{response.document_id}/download")
    file = cases.download_document(response.document_id, world, ALICE, format="docx")
    assert isinstance(file, FileResponse) and str(file.path) == str(GeneratedStorage().path_for(f"generated/{case.id}/{response.document_id}.docx"))
    assert f'filename="petition_{response.document_id}.docx"' in file.headers["content-disposition"]
    assert file.headers["cache-control"] == "no-store" and file.media_type.endswith("wordprocessingml.document")
    assert status_of(lambda: cases.download_document(response.document_id, world, MALLORY, format="docx")) == (404, "Not found")


def test_download_of_missing_or_bad_files(world):
    repo = FakeCaseRepo(world)
    case = repo.create_case("alice", {})
    gone = repo.add_document(case, "alice")
    gone.file_path = f"generated/{case.id}/{gone.id}.docx"
    assert status_of(lambda: cases.download_document(gone.id, world, ALICE, format="docx"))[0] == 404
    none = repo.add_document(case, "alice")
    assert status_of(lambda: cases.download_document(none.id, world, ALICE, format="docx"))[0] == 404
    for bad in ("../../etc/passwd", "/etc/passwd", "generated/../x.docx"):
        evil = repo.add_document(case, "alice")
        evil.file_path = bad
        assert status_of(lambda: cases.download_document(evil.id, world, ALICE, format="docx")) == (500, "Document file is unavailable")
    assert status_of(lambda: cases.download_document(98765, world, ALICE, format="docx"))[0] == 404


def test_a_database_error_is_hidden(world):
    from sqlalchemy.exc import OperationalError
    def fail(*_a, **_k):
        raise OperationalError("SELECT 1", {}, Exception("password=hunter2"))
    world.selection_repo.find_by_petition_type = fail
    chat = new_chat(world)
    code, detail = status_of(lambda: chats.send_message(chat.id, SendMessageRequest(content="x"), world, FakePetitionLlm(facts(**CRUELTY)), ALICE))
    assert code == 503 and "hunter2" not in detail and "temporarily unavailable" in detail


def test_no_static_mount_exposes_the_storage_folders():
    import inspect
    source = inspect.getsource(cases) + inspect.getsource(chats) + inspect.getsource(assistant_deps)
    assert "StaticFiles" not in source and "mount(" not in source
