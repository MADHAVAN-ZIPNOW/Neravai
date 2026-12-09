"""Notifications endpoints: who may call them and the HTTP contract. The service is replaced by fakes (the SQL is covered by test_notifications_db.py)."""
import uuid
import base64
from datetime import datetime, timezone

import pytest

from app.api.auth import USERS
from app.api.main import app
from app.petition.api import template_deps
from app.services import notifications
from tests.asgi_client import Client

PASSWORD = "test-password-not-default"
NOW = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)


def basic(user: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{PASSWORD}".encode()).decode()}


@pytest.fixture
def client():
    app.dependency_overrides[template_deps.get_session] = lambda: None
    yield Client(app)
    app.dependency_overrides.clear()


@pytest.fixture
def viewer(monkeypatch):
    monkeypatch.setitem(USERS, "vera", {"password": PASSWORD, "role": "viewer"})
    return "vera"


def item(**extra):
    return {"id": "00000000-0000-7000-8000-000000000007", "title": "Rent dispute", "kind": "ask", "question": "What is the rent?", "preview": "Rs. 18,500", "hidden": False, "at": NOW,
            "unread": True, **extra}


@pytest.mark.parametrize("method,url", [("GET", "/api/v1/notifications"), ("POST", "/api/v1/notifications/00000000-0000-7000-8000-000000000007/read"), ("POST", "/api/v1/notifications/read-all")])
def test_every_route_needs_a_login(client, method, url):
    assert client.request(method, url, None).status_code == 401


def test_a_viewer_has_notifications_of_their_own_and_the_caller_decides_whose(client, viewer, monkeypatch):
    seen = {}

    def fake_list(session, user, scope, limit):
        seen.update(user=user, limit=limit)
        return {"items": [item()], "unread": 1}

    monkeypatch.setattr(notifications, "list_notifications", fake_list)
    monkeypatch.setattr(notifications, "mark_read", lambda session, user, chat_id: seen.update(read=(user, chat_id)))
    monkeypatch.setattr(notifications, "mark_all_read", lambda session, user: seen.update(all=user))
    monkeypatch.setattr(notifications, "unread_count", lambda session, user: 0)
    headers = basic(viewer)
    listed = client.get("/api/v1/notifications?limit=5", headers)
    assert listed.status_code == 200 and listed.json()["unread"] == 1 and listed.json()["items"][0]["id"] == "00000000-0000-7000-8000-000000000007"
    assert seen["user"] == viewer and seen["limit"] == 5  # the login names the user: there is no way to name another one
    assert client.post("/api/v1/notifications/00000000-0000-7000-8000-000000000007/read", headers=headers).json() == {"unread": 0}
    assert client.post("/api/v1/notifications/read-all", headers=headers).json() == {"unread": 0}
    assert seen["read"] == (viewer, uuid.UUID("00000000-0000-7000-8000-000000000007")) and seen["all"] == viewer


def test_a_bad_or_foreign_id_is_not_found(client, viewer, monkeypatch):
    from app.petition.services.chat_service import ChatNotFound

    def stranger(session, user, chat_id):
        raise ChatNotFound()

    monkeypatch.setattr(notifications, "mark_read", stranger)
    headers = basic(viewer)
    assert client.post("/api/v1/notifications/abc/read", headers=headers).status_code == 404
    assert client.post("/api/v1/notifications/99/read", headers=headers).status_code == 404


def test_the_page_size_is_limited(client, viewer):
    assert client.get("/api/v1/notifications?limit=0", basic(viewer)).status_code == 422
    assert client.get(f"/api/v1/notifications?limit={notifications.MAX_ITEMS + 1}", basic(viewer)).status_code == 422


def test_a_legal_issue_update_is_read_through_the_same_route(client, viewer, monkeypatch):
    from app.services import legal_issues

    marked = []
    monkeypatch.setattr(legal_issues, "mark_read", lambda user, update_id: marked.append((user, update_id)) or update_id == 12)
    monkeypatch.setattr(notifications, "unread_count", lambda session, user: 3)
    headers = basic(viewer)
    assert client.post("/api/v1/notifications/issue:12/read", headers=headers).json() == {"unread": 3}
    assert client.post("/api/v1/notifications/issue:99/read", headers=headers).status_code == 404  # no such update
    assert client.post("/api/v1/notifications/issue:abc/read", headers=headers).status_code == 404
    assert marked == [(viewer, 12), (viewer, 99)]  # the caller's login names the user


def test_the_list_carries_the_source_of_an_issue_update(client, viewer, monkeypatch):
    update = item(id="issue:12", kind="issue", title="Thiruparankundram Deepathoon", question="Division Bench stays the order", category="Order",
                  source_url="https://www.livelaw.in/x-1/", source_name="LiveLaw", published_at="2026-11-28")
    monkeypatch.setattr(notifications, "list_notifications", lambda session, user, scope, limit: {"items": [update, item()], "unread": 2})
    body = client.get("/api/v1/notifications", basic(viewer)).json()
    issue = body["items"][0]
    assert issue["kind"] == "issue" and issue["source_url"] == "https://www.livelaw.in/x-1/" and issue["published_at"] == "2026-11-28" and issue["category"] == "Order"
    assert body["items"][1]["source_url"] is None  # a chat notification has no source
