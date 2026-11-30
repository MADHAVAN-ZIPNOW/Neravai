"""Notifications against a real PostgreSQL with the real schema (see test_answer_history_db.py: set HISTORY_TEST_DATABASE_URL; every test runs in one
outer transaction that is rolled back, and nothing changes the schema). Read state is a 'seen' row in the existing chat messages."""
import os

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.petition.db.case_models import ChatMessage
from app.petition.db.case_repository import CaseRepository
from app.petition.services.chat_service import ChatNotFound
from app.search.access import UNRESTRICTED
from app.services import answer_history as h
from app.services import notifications as n
from tests.test_answer_history_db import ALICE, BOB, RESTRICTED, ask, draft, make_chat, session, talk  # noqa: F401 - `session` is the fixture

pytestmark = pytest.mark.skipif(not os.environ.get("HISTORY_TEST_DATABASE_URL"), reason="set HISTORY_TEST_DATABASE_URL to run the database tests")


@pytest.fixture(autouse=True)
def no_issue_updates(monkeypatch):
    """These tests are about chat notifications; the legal-issue rows live in the shared audit_log and are covered by test_legal_issues.py."""
    from app.services import legal_issues
    monkeypatch.setattr(legal_issues, "list_updates", lambda user, limit: ([], 0))
    monkeypatch.setattr(legal_issues, "mark_all_read", lambda user: None)


def bell(session, user=ALICE, scope=UNRESTRICTED, limit=20):
    return n.list_notifications(session, user, scope, limit)


def legacy_answer(session, chat_id, question="Old question?", answer="Old answer."):
    """A conversation as it was saved BEFORE Notifications existed: the answer row, and no seen row."""
    with session.begin():
        CaseRepository(session).add_message(chat_id, "system", h.envelope("chat", q=question, a=answer, ans=None))


def seen_rows(session, chat_id):
    with session.begin():
        return list(session.execute(select(ChatMessage.content).where(ChatMessage.chat_session_id == chat_id, ChatMessage.content.like(h.SEEN_LIKE))).scalars())


# ---- baseline: existing conversations are read -----------------------------------------------------------------------------------------

def test_conversations_saved_before_the_feature_are_read_and_not_listed(session):
    chat = make_chat(session)
    legacy_answer(session, chat)
    assert bell(session) == {"items": [], "unread": 0}
    n.mark_read(session, ALICE, chat)  # opening an old conversation must not turn it into a notification
    n.mark_all_read(session, ALICE)
    assert bell(session) == {"items": [], "unread": 0} and seen_rows(session, chat) == []


def test_the_first_new_answer_in_an_old_conversation_is_unread_but_the_old_ones_stay_read(session):
    chat = make_chat(session)
    legacy_answer(session, chat)
    talk(session, chat, "New question?", "New answer.")
    shown = bell(session)
    assert shown["unread"] == 1 and len(shown["items"]) == 1
    assert shown["items"][0]["question"] == "New question?" and shown["items"][0]["unread"] is True
    marker = h.parse_envelope(seen_rows(session, chat)[0])
    assert marker["k"] == "seen" and marker["upto"] > 0  # the baseline sits right behind the old answer


# ---- new answers, previews, unread counts ----------------------------------------------------------------------------------------------

def test_a_new_answer_creates_one_unread_notification_with_the_latest_question_and_a_preview(session):
    chat = make_chat(session, title="Rent dispute")
    ask(session, chat, "What is the rent?", "The rent is Rs. 18,500. [1]")
    ask(session, chat, "When does the lease end?", "It ends on 31 March 2027. [1]")
    shown = bell(session)
    assert shown["unread"] == 1 and len(shown["items"]) == 1  # ONE per conversation, however many answers
    item = shown["items"][0]
    assert item["id"] == str(chat) and item["title"] == "Rent dispute" and item["kind"] == "ask" and item["unread"] is True and not item["hidden"]
    assert item["question"] == "When does the lease end?" and item["preview"] == "It ends on 31 March 2027." and "QUOTED-SOURCE-TEXT" not in str(item)


def test_a_general_reply_is_a_notification_too_and_long_text_is_shortened(session):
    chat = make_chat(session)
    talk(session, chat, "q " * 300, "word " * 200)
    item = bell(session)["items"][0]
    assert item["kind"] == "chat" and len(item["question"]) <= n.QUESTION_CHARS and len(item["preview"]) <= n.PREVIEW_CHARS and item["preview"].endswith("…")


def test_drafting_messages_alone_never_create_a_notification(session):
    draft(session, make_chat(session))
    assert bell(session) == {"items": [], "unread": 0}


def test_the_unread_count_counts_conversations_and_covers_more_than_one_page(session):
    chats = [make_chat(session, title=f"c{i}") for i in range(5)]
    for chat in chats:
        talk(session, chat)
    page = bell(session, limit=2)
    assert len(page["items"]) == 2 and page["unread"] == 5 and n.unread_count(session, ALICE) == 5
    assert [item["title"] for item in page["items"]] == ["c4", "c3"]  # newest first


# ---- marking read ----------------------------------------------------------------------------------------------------------------------

def test_marking_one_read_lowers_the_count_and_keeps_the_notification_listed(session):
    first, second = make_chat(session, title="one"), make_chat(session, title="two")
    talk(session, first), talk(session, second)
    n.mark_read(session, ALICE, first)
    shown = bell(session)
    assert shown["unread"] == 1 and {i["title"]: i["unread"] for i in shown["items"]} == {"one": False, "two": True}
    n.mark_read(session, ALICE, first)  # twice changes nothing
    assert bell(session)["unread"] == 1 and len(seen_rows(session, first)) == 1


def test_marking_read_twice_writes_nothing_the_second_time(session):
    chat = make_chat(session)
    talk(session, chat)
    n.mark_read(session, ALICE, chat)
    before = newest_id(session)
    n.mark_read(session, ALICE, chat)
    assert newest_id(session) == before


def test_mark_all_read_clears_the_count_for_the_user_only(session):
    mine = [make_chat(session) for _ in range(3)]
    his = make_chat(session, user=BOB)
    for chat in mine:
        talk(session, chat)
    talk(session, his, user=BOB)
    n.mark_all_read(session, ALICE)
    assert bell(session)["unread"] == 0 and all(not i["unread"] for i in bell(session)["items"])
    assert bell(session, BOB)["unread"] == 1  # Bob's notification is untouched


def test_a_newer_answer_makes_a_read_conversation_unread_again(session):
    chat = make_chat(session)
    talk(session, chat)
    n.mark_read(session, ALICE, chat)
    assert bell(session)["unread"] == 0
    talk(session, chat, "Another question?", "Another answer.")
    shown = bell(session)
    assert shown["unread"] == 1 and shown["items"][0]["question"] == "Another question?"
    n.mark_read(session, ALICE, chat)  # what the page does after showing an answer in the open conversation
    assert bell(session)["unread"] == 0 and len(seen_rows(session, chat)) == 1


def test_read_state_persists_across_sessions(session):
    chat = make_chat(session)
    talk(session, chat)
    n.mark_read(session, ALICE, chat)
    talk(session, chat, "Later?", "Later.")
    session.close()  # a new request, a new login: everything comes from the stored rows
    assert bell(session)["unread"] == 1
    n.mark_read(session, ALICE, chat)
    session.close()
    assert bell(session)["unread"] == 0


# ---- user isolation --------------------------------------------------------------------------------------------------------------------

def test_a_user_only_sees_and_changes_their_own_notifications(session):
    chat = make_chat(session)
    talk(session, chat)
    assert bell(session, BOB) == {"items": [], "unread": 0}
    with pytest.raises(ChatNotFound):
        n.mark_read(session, BOB, chat)
    with pytest.raises(ChatNotFound):
        n.mark_read(session, ALICE, 987654321)
    assert bell(session)["unread"] == 1  # Bob's attempt changed nothing


# ---- document access -------------------------------------------------------------------------------------------------------------------

def test_a_preview_of_a_document_answer_is_hidden_when_a_source_is_no_longer_open_to_the_user(session):
    chat = make_chat(session)
    ask(session, chat, "What is the rent?", "The rent is Rs. 18,500. [1]", document=31)
    allowed = bell(session)["items"][0]
    assert "18,500" in allowed["preview"] and allowed["hidden"] is False
    hidden = bell(session, scope=RESTRICTED)["items"][0]
    assert hidden["hidden"] is True and "18,500" not in str(hidden) and hidden["preview"] == h.HIDDEN_REASON
    assert hidden["question"] == "What is the rent?"  # the user's own question is still theirs


def test_a_refused_answer_shows_its_reason_as_the_preview(session):
    chat = make_chat(session)
    payload = {"answer": None, "status": "insufficient", "confidence": "insufficient", "partial": False, "citations": [], "model": None, "trace_id": "t",
               "refusal": {"reason": "The documents do not say.", "next_steps": []}}
    assert h.save_turn(session, ALICE, chat, "ask", "Who won?", None, payload)
    item = bell(session)["items"][0]
    assert item["preview"] == "The documents do not say." and item["hidden"] is False


# ---- the seen rows stay out of Answer History and shared links -------------------------------------------------------------------------

def test_seen_rows_do_not_appear_in_answer_history(session):
    chat = make_chat(session, title="Rent dispute")
    ask(session, chat)
    n.mark_read(session, ALICE, chat)
    assert seen_rows(session, chat)
    opened = h.get_conversation(session, ALICE, chat, UNRESTRICTED)
    assert [t["kind"] for t in opened["turns"]] == ["ask"] and "seen" not in str(opened) and opened["kinds"] == ["ask"] and opened["pinned"] is False
    items, total = h.list_history(session, ALICE, UNRESTRICTED)
    assert total == 1 and items[0]["kinds"] == ["ask"] and items[0]["snippet"] is None
    assert h.list_history(session, ALICE, UNRESTRICTED, q="seen")[1] == 0 and h.list_history(session, ALICE, UNRESTRICTED, q="upto")[1] == 0
    assert h.list_history(session, ALICE, UNRESTRICTED, kind="pinned")[1] == 0 and h.list_history(session, ALICE, UNRESTRICTED, kind="draft")[1] == 0


def test_seen_rows_do_not_reach_the_petition_chat(session):
    chat = make_chat(session)
    ask(session, chat)
    assert CaseRepository(session).list_messages(chat) == []


def test_a_shared_link_shows_the_turns_only_never_the_read_marker(session):
    chat = make_chat(session)
    ask(session, chat, "What is the rent?", "The rent is Rs. 18,500. [1]")
    share = h.create_share(session, ALICE, chat)
    n.mark_read(session, ALICE, chat)
    shared = h.get_shared(session, share["token"])
    assert [t["question"] for t in shared["turns"]] == ["What is the rent?"] and "seen" not in str(shared) and "upto" not in str(shared)


def test_deleting_a_conversation_removes_its_notification(session):
    chat = make_chat(session)
    talk(session, chat)
    h.delete_conversation(session, ALICE, chat)
    assert bell(session) == {"items": [], "unread": 0}


def newest_id(session):
    with session.begin():
        return session.execute(select(func.max(ChatMessage.id))).scalar_one()
