"""Answer History endpoints and the two places that save into it. The service is replaced by fakes here (the SQL is covered by
test_answer_history_db.py), so these tests are about the HTTP contract, who may call it, and that saving can never break an answer."""
import uuid
import base64
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.api import chat_intent, rag_answers
from app.api.auth import USERS
from app.api.main import app
from app.petition.api import template_deps
from app.petition.services import chat_service
from app.rag.metrics import METRICS
from app.services import answer_history
from tests.asgi_client import Client
from tests.rag_answer_helpers import GOOD_CLAIM, QUESTION, TWO_SOURCES, FakeLlm, model_json, service, settings

PASSWORD = "test-password-not-default"
ADMIN = next(name for name, user in USERS.items() if user["role"] == "admin")
NOW = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)


def basic(user: str, password: str = PASSWORD) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


@pytest.fixture
def client():
    app.dependency_overrides[template_deps.get_session] = lambda: None  # the fakes below never touch the session
    yield Client(app)
    app.dependency_overrides.clear()


@pytest.fixture
def viewer(monkeypatch):
    monkeypatch.setitem(USERS, "vera", {"password": PASSWORD, "role": "viewer"})
    return "vera"


def summary(**extra):
    return {"id": "00000000-0000-7000-8000-000000000007", "title": "Rent dispute", "kinds": ["ask"], "pinned": False, "updated_at": NOW, "snippet": None, "matched_in": None, **extra}


# ---- who may call it -------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("method,url,body", [("GET", "/api/v1/history", None), ("POST", "/api/v1/history", None), ("GET", "/api/v1/history/00000000-0000-7000-8000-000000000007", None),
                                              ("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"pinned": True}), ("DELETE", "/api/v1/history/00000000-0000-7000-8000-000000000007", None)])
def test_every_route_needs_a_login(client, method, url, body):
    assert client.request(method, url, body).status_code == 401


def test_a_viewer_has_a_history_of_their_own(client, viewer, monkeypatch):
    seen = {}

    def fake_list(session, user, scope, **kwargs):
        seen.update(user=user, unrestricted=scope.unrestricted, **kwargs)
        return [summary()], 1

    monkeypatch.setattr(answer_history, "list_history", fake_list)
    monkeypatch.setattr(chat_service, "create_chat", lambda session, user, title: SimpleNamespace(id="00000000-0000-7000-8000-000000000009", title="New chat", user=user))
    monkeypatch.setattr(answer_history, "get_conversation", lambda session, user, chat_id, scope: {**summary(), "turns": []})
    monkeypatch.setattr(answer_history, "set_pinned", lambda *args: None)
    monkeypatch.setattr(answer_history, "delete_conversation", lambda *args: None)
    headers = basic(viewer)
    listed = client.get("/api/v1/history", headers)
    assert listed.status_code == 200 and listed.json()["total"] == 1
    assert seen["user"] == viewer  # the caller's own name decides whose history it is: there is no way to name another user
    assert client.post("/api/v1/history", headers=headers).json() == {"id": "00000000-0000-7000-8000-000000000009", "title": "New chat"}
    assert client.get("/api/v1/history/00000000-0000-7000-8000-000000000007", headers).status_code == 200
    assert client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"pinned": True}, headers).status_code == 200
    assert client.request("DELETE", "/api/v1/history/00000000-0000-7000-8000-000000000007", None, headers).status_code == 204


def test_the_petition_chat_routes_stay_closed_to_viewers(viewer, client):
    assert client.get("/api/chats", basic(viewer)).status_code == 403


# ---- the list --------------------------------------------------------------------------------------------------------------------------

def test_the_query_is_passed_through_as_search_filter_dates_and_page(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(answer_history, "list_history", lambda session, user, scope, **kw: (seen.update(kw) or [summary(snippet="…498A…", matched_in="answer")], 41))
    response = client.get("/api/v1/history?q=Section%20498A&filter=ask&from=2026-11-01T00:00:00%2B05:30&to=2026-11-30T00:00:00%2B05:30&limit=20&offset=40", basic(ADMIN))
    body = response.json()
    assert response.status_code == 200 and body["total"] == 41 and body["items"][0]["matched_in"] == "answer"
    assert seen["q"] == "Section 498A" and seen["kind"] == "ask" and seen["limit"] == 20 and seen["offset"] == 40
    assert seen["date_from"].isoformat().startswith("2026-11-01T00:00:00") and seen["date_to"].day == 30
    assert body["items"][0]["updated_at"].startswith("2026-11-26")


@pytest.mark.parametrize("query", ["limit=0", "limit=201", "offset=-1", "filter=everything", "from=yesterday", "q=" + "x" * 201])
def test_a_bad_query_is_refused(client, query):
    assert client.get(f"/api/v1/history?{query}", basic(ADMIN)).status_code == 422


# ---- one conversation ------------------------------------------------------------------------------------------------------------------

def test_a_conversation_comes_back_with_its_stored_turns(client, monkeypatch):
    turn = {"id": "m1", "kind": "ask", "at": NOW, "question": "Rent?", "reply": None, "error": None,
            "answer": {"answer": "Rs. 18,500 [1]", "citations": [{"marker": 1, "document_id": 31, "page_start": 2, "page_end": 2, "quotes": ["Rs. 18,500"]}]}}
    monkeypatch.setattr(answer_history, "get_conversation", lambda session, user, chat_id, scope: {**summary(), "turns": [turn]})
    body = client.get("/api/v1/history/00000000-0000-7000-8000-000000000007", basic(ADMIN)).json()
    assert body["turns"][0]["answer"]["citations"][0]["document_id"] == 31 and body["kinds"] == ["ask"]


def test_a_stranger_or_unknown_id_is_not_found_and_never_forbidden(client, monkeypatch):
    def not_found(*args, **kwargs):
        raise chat_service.ChatNotFound()
    for name in ("get_conversation", "rename", "set_pinned", "delete_conversation"):
        monkeypatch.setattr(answer_history, name, not_found)
    headers = basic(ADMIN)
    assert client.get("/api/v1/history/00000000-0000-7000-8000-000000000007", headers).status_code == 404
    assert client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"title": "x"}, headers).status_code == 404
    assert client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"pinned": True}, headers).status_code == 404
    assert client.request("DELETE", "/api/v1/history/00000000-0000-7000-8000-000000000007", None, headers).status_code == 404
    assert client.get("/api/v1/history/not-a-number", headers).status_code == 404
    assert client.get("/api/v1/history/p-7", headers).status_code == 404


def test_rename_and_pin_are_separate_changes(client, monkeypatch):
    calls = []
    monkeypatch.setattr(answer_history, "rename", lambda session, user, chat_id, title: calls.append(("rename", user, chat_id, title)))
    monkeypatch.setattr(answer_history, "set_pinned", lambda session, user, chat_id, pinned: calls.append(("pin", user, chat_id, pinned)))
    monkeypatch.setattr(answer_history, "get_conversation", lambda session, user, chat_id, scope: {**summary(title="New title", pinned=True), "turns": []})
    response = client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"title": "New title"}, basic(ADMIN))
    assert response.status_code == 200 and "turns" not in response.json() and response.json()["title"] == "New title"
    client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", {"pinned": True}, basic(ADMIN))
    assert calls == [("rename", ADMIN, uuid.UUID("00000000-0000-7000-8000-000000000007"), "New title"), ("pin", ADMIN, uuid.UUID("00000000-0000-7000-8000-000000000007"), True)]


@pytest.mark.parametrize("body", [{}, {"title": ""}, {"title": "   "}, {"title": "x" * 121}, {"pinned": "maybe"}, {"title": "ok", "extra": 1}])
def test_a_bad_change_is_refused(client, body):
    assert client.request("PATCH", "/api/v1/history/00000000-0000-7000-8000-000000000007", body, basic(ADMIN)).status_code == 422


# ---- saving from the answer endpoints --------------------------------------------------------------------------------------------------

@pytest.fixture
def rag(monkeypatch):
    monkeypatch.setattr(rag_answers, "rewrite", lambda question, answer, model, effort, run_query=None: answer)
    config = settings(endpoint_enabled=True)
    svc = service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), config=config, metrics=METRICS)
    app.dependency_overrides[rag_answers.get_settings] = lambda: config
    app.dependency_overrides[rag_answers.get_service] = lambda: svc
    METRICS.reset()
    yield
    app.dependency_overrides.clear()


def test_a_document_answer_is_saved_in_the_callers_conversation(rag, monkeypatch):
    saved = []
    monkeypatch.setattr(answer_history, "record_turn", lambda *args: saved.append(args))
    response = Client(app).post("/api/v1/rag/answers", {"question": QUESTION, "conversation_id": "00000000-0000-7000-8000-000000000012"}, basic(ADMIN))
    assert response.status_code == 200 and response.json()["status"] == "answered"
    user, conversation, kind, question, text, answer = saved[0]
    assert (user, conversation, kind, question) == (ADMIN, "00000000-0000-7000-8000-000000000012", "ask", QUESTION)
    assert text and answer.citations  # the whole answer, citations included


def test_saving_needs_a_conversation_and_without_one_nothing_is_written(rag, monkeypatch):
    def no_database():
        raise AssertionError("no conversation id: the database must not be touched")
    monkeypatch.setattr(template_deps, "session_factory", no_database)
    assert Client(app).post("/api/v1/rag/answers", {"question": QUESTION}, basic(ADMIN)).status_code == 200


def test_a_failing_save_never_breaks_the_answer_and_logs_no_text(rag, monkeypatch, caplog):
    def broken():
        raise RuntimeError(f"database down while saving {QUESTION}")
    monkeypatch.setattr(template_deps, "session_factory", broken)
    with caplog.at_level(logging.INFO):
        response = Client(app).post("/api/v1/rag/answers", {"question": QUESTION, "conversation_id": "00000000-0000-7000-8000-000000000012"}, basic(ADMIN))
    assert response.status_code == 200 and response.json()["answer"]
    lines = [r.getMessage() for r in caplog.records if r.name == "app.history"]
    assert lines == ["history.save failed kind=ask error=RuntimeError"]
    assert QUESTION not in caplog.text and response.json()["answer"] not in caplog.text


def test_the_saved_copy_is_never_marked_as_served_from_the_cache(monkeypatch):
    captured = {}

    @contextmanager
    def fake_session():
        yield "session"

    monkeypatch.setattr(template_deps, "session_factory", lambda: (lambda: fake_session()))
    monkeypatch.setattr(answer_history, "save_turn", lambda session, user, chat_id, kind, question, text, payload: captured.update(payload=payload, chat_id=chat_id) or True)
    answer = SimpleNamespace(model_dump=lambda mode: {"answer": "x", "from_cache": True, "citations": []})
    assert answer_history.record_turn("u", "00000000-0000-7000-8000-000000000012", "ask", "q", "x", answer) is True
    assert str(captured["chat_id"]) == "00000000-0000-7000-8000-000000000012" and captured["payload"]["from_cache"] is False


def test_a_general_reply_is_saved_and_a_failure_to_save_does_not_matter(client, monkeypatch):
    saved = []
    monkeypatch.setattr(chat_intent, "reply_full", lambda message, history, petition, **kw: ("One month.", [], "model"))
    monkeypatch.setattr(answer_history, "record_turn", lambda *args: saved.append(args))
    body = {"message": "Limitation period?", "conversation_id": "00000000-0000-7000-8000-000000000012"}
    assert client.post("/api/chat/reply", body, basic(ADMIN)).json()["reply"] == "One month."
    assert saved == [(ADMIN, "00000000-0000-7000-8000-000000000012", "chat", "Limitation period?", "One month.")]
    monkeypatch.undo()
    monkeypatch.setattr(chat_intent, "reply_full", lambda message, history, petition, **kw: ("One month.", [], "model"))
    monkeypatch.setattr(template_deps, "session_factory", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert client.post("/api/chat/reply", body, basic(ADMIN)).status_code == 200
