"""Sharing a conversation by a read-only link: the pure rules, the HTTP contract (fakes), and the database behaviour (rolled-back transactions, see
test_answer_history_db.py). A share is one 'system' row in the chat; nothing else is stored."""
import uuid
import base64
import os
from datetime import datetime, timezone

import pytest

from app.api import history
from app.api.auth import USERS
from app.api.main import app
from app.petition.api import template_deps
from app.petition.services import chat_service
from app.petition.services.chat_service import ChatNotFound
from app.petition.db.case_repository import CaseRepository
from app.search.access import UNRESTRICTED
from app.services import answer_history as h
from tests.asgi_client import Client
from tests.test_answer_history_db import ALICE, BOB, RESTRICTED, ask, draft, listed, make_chat, session, talk  # noqa: F401 - `session` is the fixture
from tests.test_answer_history_logic import answer_with

PASSWORD = "test-password-not-default"
ADMIN = next(name for name, user in USERS.items() if user["role"] == "admin")
NOW = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
needs_database = pytest.mark.skipif(not os.environ.get("HISTORY_TEST_DATABASE_URL"), reason="set HISTORY_TEST_DATABASE_URL to run the database tests")


def basic(user: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{PASSWORD}".encode()).decode()}


# ---- pure rules ------------------------------------------------------------------------------------------------------------------------

def test_a_share_row_is_found_by_its_prefix_and_a_token_has_one_strict_shape():
    assert h.envelope("share", t="abc", upto=5).startswith(h.SHARE_LIKE.rstrip("%"))
    assert h.TOKEN_PATTERN.match("00000000-0000-7000-8000-000000000012." + "a" * 22) and h.TOKEN_PATTERN.match("00000000-0000-7000-8000-000000000007.A_-" + "b" * 14)
    for bad in ("", "00000000-0000-7000-8000-000000000012", "00000000-0000-7000-8000-000000000012.", "00000000-0000-7000-8000-000000000012.short", "x.aaaaaaaaaaaaaaaaaaaaaa", "00000000-0000-7000-8000-000000000012." + "a" * 22 + "/", "00000000-0000-7000-8000-000000000012." + "a" * 65, "1" * 19 + "." + "a" * 22, "../etc/passwd"):
        assert not h.TOKEN_PATTERN.match(bad), bad


def test_a_shared_answer_has_the_text_and_source_names_but_never_a_quote_or_internal_detail():
    original = {**answer_with(31, 32), "model": {"model": "claude-x", "prompt_version": "v1"}, "trace_id": "secret-trace", "from_cache": True,
                "retrieval": {"methods_used": ["dense"]}, "verdict": {"verdict": "sufficient"}, "grounding": {"claims_kept": 1}}
    original["citations"][0].update(section="Clause 3", found_by=["kg"], source_url="/private")
    shown = h.public_answer(original)
    assert shown["answer"].startswith("The rent") and shown["status"] == "answered"
    assert [(c["document_id"], c["page_start"], c["section"]) for c in shown["citations"]] == [(31, 2, "Clause 3"), (32, 2, None)]
    text = str(shown)
    for secret in ("Rs. 18,500'", "secret-trace", "claude-x", "prompt_version", "sufficient", "/private", "retrieval", "grounding"):
        assert secret not in text, secret
    assert all(c["quotes"] == [] and c["chunk_id"] == 0 and c["found_by"] == [] for c in shown["citations"]) and shown["from_cache"] is False


def test_a_refusal_is_carried_over_as_it_is():
    refusal = {"answer": None, "status": "insufficient", "confidence": "insufficient", "partial": False, "citations": [], "model": None, "trace_id": "t",
               "refusal": {"reason": "no sources", "next_steps": ["upload"]}}
    assert h.public_answer(refusal)["refusal"]["reason"] == "no sources" and h.public_answer(refusal)["citations"] == []


def test_an_owner_who_no_longer_exists_has_no_document_access():
    assert h.owner_scope("nobody-with-this-name").denies_everything


# ---- the HTTP contract -----------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client():
    app.dependency_overrides[template_deps.get_session] = lambda: None
    yield Client(app)
    app.dependency_overrides.clear()


@pytest.fixture
def viewer(monkeypatch):
    monkeypatch.setitem(USERS, "vera", {"password": PASSWORD, "role": "viewer"})
    return "vera"


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_making_checking_or_stopping_a_share_needs_a_login(client, method):
    assert client.request(method, "/api/v1/history/00000000-0000-7000-8000-000000000007/share", None).status_code == 401


def test_the_shared_link_itself_needs_no_login_and_names_no_owner(client, monkeypatch):
    monkeypatch.setattr(h, "get_shared", lambda session, token: {"title": "Rent", "shared_at": NOW, "turns": [
        {"id": "t0", "kind": "chat", "at": NOW, "question": "q", "reply": "a", "answer": None, "error": None}]})
    response = client.get("/api/v1/shared/" + "7." + "a" * 22)  # no Authorization header at all
    assert response.status_code == 200 and response.json()["turns"][0]["reply"] == "a"
    assert set(response.json()) == {"title", "shared_at", "turns"}


def test_the_public_link_is_never_cached_or_indexed(monkeypatch):
    from fastapi import Response
    monkeypatch.setattr(h, "get_shared", lambda session, token: {"title": "t", "shared_at": NOW, "turns": []})
    reply = Response()
    history.read_shared("7." + "a" * 22, reply, None)
    assert reply.headers["cache-control"] == "no-store" and "noindex" in reply.headers["x-robots-tag"] and reply.headers["referrer-policy"] == "no-referrer"


def test_every_bad_link_is_the_same_plain_404(client, monkeypatch):
    def gone(session, token):
        raise chat_service.ChatNotFound()
    monkeypatch.setattr(h, "get_shared", gone)
    for token in ("7." + "a" * 22, "garbage", "7.short", "x" * 300):
        response = client.get("/api/v1/shared/" + token)
        assert response.status_code == 404 and response.json() == {"detail": "Not found"}


def test_a_viewer_can_share_their_own_conversation_and_the_owner_is_the_caller(client, viewer, monkeypatch):
    seen = []
    monkeypatch.setattr(h, "create_share", lambda session, user, chat_id: seen.append((user, chat_id)) or {"shared": True, "token": "00000000-0000-7000-8000-000000000007.abc", "shared_at": NOW})
    monkeypatch.setattr(h, "share_status", lambda session, user, chat_id: {"shared": False, "token": None, "shared_at": None})
    monkeypatch.setattr(h, "revoke_share", lambda session, user, chat_id: seen.append(("revoked", user, chat_id)))
    headers = basic(viewer)
    assert client.post("/api/v1/history/00000000-0000-7000-8000-000000000007/share", headers=headers).json()["token"] == "00000000-0000-7000-8000-000000000007.abc"
    assert client.get("/api/v1/history/00000000-0000-7000-8000-000000000007/share", headers).json() == {"shared": False, "token": None, "shared_at": None}
    assert client.request("DELETE", "/api/v1/history/00000000-0000-7000-8000-000000000007/share", None, headers).status_code == 204
    assert seen == [(viewer, uuid.UUID("00000000-0000-7000-8000-000000000007")), ("revoked", viewer, uuid.UUID("00000000-0000-7000-8000-000000000007"))]


def test_sharing_someone_elses_or_an_empty_conversation_is_refused(client, monkeypatch):
    def not_found(*args):
        raise chat_service.ChatNotFound()
    for name in ("create_share", "share_status", "revoke_share"):
        monkeypatch.setattr(h, name, not_found)
    headers = basic(ADMIN)
    assert [client.request(m, "/api/v1/history/00000000-0000-7000-8000-000000000007/share", None, headers).status_code for m in ("GET", "POST", "DELETE")] == [404, 404, 404]

    def empty(*args):
        raise h.NothingToShare()
    monkeypatch.setattr(h, "create_share", empty)
    assert client.post("/api/v1/history/00000000-0000-7000-8000-000000000007/share", headers=headers).status_code == 422


# ---- the database ----------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def open_documents(monkeypatch):
    """The owner may see every document (the usual setting): what the share shows is then decided only by the share itself."""
    monkeypatch.setattr(h, "owner_scope", lambda username: UNRESTRICTED)


@needs_database
def test_a_share_shows_the_conversation_as_it_was_with_source_names_and_no_quote(session, open_documents):
    chat = make_chat(session, title="Rent dispute")
    draft(session, chat, question="Client Meena of Madurai", reply="Noted.")
    ask(session, chat)
    talk(session, chat)
    link = h.create_share(session, ALICE, chat)
    assert link["shared"] and link["token"].startswith(f"{chat}.") and len(link["token"].split(".")[1]) >= 16
    view = h.get_shared(session, link["token"])
    assert view["title"] == "Rent dispute" and [t["kind"] for t in view["turns"]] == ["draft", "ask", "chat"]
    cited = view["turns"][1]["answer"]["citations"][0]
    assert cited["document_id"] == 31 and cited["page_start"] == 2 and cited["quotes"] == []
    assert "QUOTED-SOURCE-TEXT" not in str(view) and ALICE not in str(view) and "user_id" not in str(view)


@needs_database
def test_messages_added_after_the_link_was_made_wait_for_a_new_link(session, open_documents):
    chat = make_chat(session)
    ask(session, chat, question="First question?")
    first = h.create_share(session, ALICE, chat)
    talk(session, chat, question="LATER-QUESTION", reply="LATER-REPLY")
    assert "LATER" not in str(h.get_shared(session, first["token"])) and len(h.get_shared(session, first["token"])["turns"]) == 1
    second = h.create_share(session, ALICE, chat)
    assert second["token"] != first["token"] and len(h.get_shared(session, second["token"])["turns"]) == 2
    with pytest.raises(ChatNotFound):
        h.get_shared(session, first["token"])  # a new link replaces the old one


@needs_database
def test_stopping_the_share_kills_the_link_and_every_failure_looks_the_same(session, open_documents):
    chat = make_chat(session)
    talk(session, chat)
    token = h.create_share(session, ALICE, chat)["token"]
    assert h.get_shared(session, token)["turns"]
    h.revoke_share(session, ALICE, chat)
    assert h.share_status(session, ALICE, chat) == {"shared": False, "token": None, "shared_at": None}
    for candidate in (token, f"{chat}." + "x" * 22, f"{chat + 1}." + token.split(".")[1], "nonsense", "", f"{chat}.short"):
        with pytest.raises(ChatNotFound):
            h.get_shared(session, candidate)


@needs_database
def test_a_wrong_secret_never_opens_a_conversation(session, open_documents):
    chat = make_chat(session)
    talk(session, chat)
    secret = h.create_share(session, ALICE, chat)["token"].split(".")[1]
    forged = f"{chat}." + ("A" if secret[0] != "A" else "B") + secret[1:]
    with pytest.raises(ChatNotFound):
        h.get_shared(session, forged)


@needs_database
def test_only_the_owner_can_make_check_or_stop_a_share(session, open_documents):
    chat = make_chat(session)
    talk(session, chat)
    token = h.create_share(session, ALICE, chat)["token"]
    for action in (lambda: h.create_share(session, BOB, chat), lambda: h.share_status(session, BOB, chat), lambda: h.revoke_share(session, BOB, chat)):
        with pytest.raises(ChatNotFound):
            action()
    assert h.get_shared(session, token)["turns"]  # bob's attempts changed nothing


@needs_database
def test_an_empty_conversation_cannot_be_shared(session):
    chat = make_chat(session)
    h.set_pinned(session, ALICE, chat, True)  # only a pin row: still nothing to share
    with pytest.raises(h.NothingToShare):
        h.create_share(session, ALICE, chat)


@needs_database
def test_the_share_record_never_shows_up_in_lists_search_turns_or_petition_reads(session, open_documents):
    chat = make_chat(session)
    draft(session, chat)
    talk(session, chat)
    secret = h.create_share(session, ALICE, chat)["token"].split(".")[1]
    items, total = listed(session)
    assert total == 1 and items[0]["kinds"] == ["draft", "chat"] and items[0]["pinned"] is False
    assert listed(session, q=secret)[0] == [] and listed(session, q="share")[0] == []
    assert [t["kind"] for t in h.get_conversation(session, ALICE, chat, UNRESTRICTED)["turns"]] == ["draft", "chat"]
    with session.begin():
        assert [m.role for m in CaseRepository(session).list_messages(chat)] == ["user", "assistant"]
    assert secret not in chat_service.get_chat_detail(session, ALICE, chat).model_dump_json()


@needs_database
def test_what_the_link_shows_follows_the_owners_document_access_and_fails_closed(session, monkeypatch):
    chat = make_chat(session)
    ask(session, chat)
    talk(session, chat)
    token = h.create_share(session, ALICE, chat)["token"]
    view = h.get_shared(session, token)  # alice is not a configured user here: nothing is allowed, so the answer that cites documents is not shown
    assert view["turns"][0]["answer"]["answer"] is None and view["turns"][0]["answer"]["citations"] == []
    assert view["turns"][1]["reply"].startswith("One month")
    monkeypatch.setattr(h, "owner_scope", lambda username: RESTRICTED)
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: set())
    assert h.get_shared(session, token)["turns"][0]["answer"]["answer"] is None
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: set(ids))
    assert h.get_shared(session, token)["turns"][0]["answer"]["answer"].startswith("The rent")


@needs_database
def test_clearing_or_deleting_the_conversation_ends_the_share(session, open_documents):
    cleared, removed = make_chat(session, title="a"), make_chat(session, title="b")
    for chat in (cleared, removed):
        talk(session, chat)
    tokens = [h.create_share(session, ALICE, chat)["token"] for chat in (cleared, removed)]
    chat_service.clear_chat(session, ALICE, cleared)
    h.delete_conversation(session, ALICE, removed)
    for token in tokens:
        with pytest.raises(ChatNotFound):
            h.get_shared(session, token)


# ---- Claude Ability: what Claude made is shared with the conversation, snapshot and token rules unchanged ------------------------------------
ARTIFACT_REPLY = 'Here is a small page.\n```artifact tool "Tip calculator"\n<html><body><script>document.title="x"</script></body></html>\n```'


@needs_database
def test_an_artifact_is_shared_as_the_saved_text_in_the_same_snapshot_and_a_later_change_waits_for_a_new_link(session, open_documents):
    chat = make_chat(session, title="Made-up tools")
    talk(session, chat, question="make a tip calculator", reply=ARTIFACT_REPLY)
    link = h.create_share(session, ALICE, chat)
    view = h.get_shared(session, link["token"])
    assert view["turns"][0]["reply"] == ARTIFACT_REPLY  # the visitor's screen turns this text into a card that only runs when they choose (artifact-card.tsx)
    assert ALICE not in str(view) and "user_id" not in str(view)
    talk(session, chat, question="make it blue", reply=ARTIFACT_REPLY.replace("Tip", "Blue tip"))
    assert "Blue tip" not in str(h.get_shared(session, link["token"]))  # an edit is a new turn: the old link still shows what was shared


@needs_database
def test_the_context_for_a_follow_up_includes_the_newest_artifact_whole_for_its_owner_only(session):
    chat = make_chat(session)
    big = ARTIFACT_REPLY.replace("<body>", "<body>" + "<p>x</p>" * 1500)
    talk(session, chat, question="make a page", reply=big)
    assert h.load_context(session, ALICE, chat, UNRESTRICTED, 6)[1]["content"] == big.strip()
    assert h.load_context(session, BOB, chat, UNRESTRICTED, 6) == []
