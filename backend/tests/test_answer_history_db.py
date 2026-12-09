"""Answer History against a real PostgreSQL with the real schema: the SQL of list, search, filters, pagination, pin, rename and delete, user
isolation, and the promise that history rows never reach the petition code.

Set HISTORY_TEST_DATABASE_URL (for example the dev database: postgresql+psycopg://user:password@postgres:5432/lawyerai). Nothing is ever committed:
every test runs inside ONE outer transaction that is rolled back at the end, and nothing here changes the schema (no DDL). Skipped without the URL.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.petition.db.case_models import Case, ChatMessage, ChatSession
from app.petition.db.case_repository import CaseRepository
from app.petition.services import case_facts as cf
from app.petition.services import chat_service
from app.petition.services.claude_replies import _history
from app.petition.services.chat_service import ChatNotFound
from app.search.access import UNRESTRICTED, AccessScope
from app.services import answer_history as h

pytestmark = pytest.mark.skipif(not os.environ.get("HISTORY_TEST_DATABASE_URL"), reason="set HISTORY_TEST_DATABASE_URL to run the database tests")
ALICE, BOB = "history_test_alice", "history_test_bob"
RESTRICTED = AccessScope(document_ids=(1,))


@pytest.fixture
def session():
    engine = create_engine(os.environ["HISTORY_TEST_DATABASE_URL"])
    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield db
    finally:
        db.close()
        outer.rollback()  # nothing of this test is kept
        connection.close()
        engine.dispose()


def make_chat(session, user=ALICE, title="New chat", case_data=None, updated_at=None) -> int:
    with session.begin():
        repo = CaseRepository(session)
        case = repo.create_case(user, case_data if case_data is not None else {"facts": cf.empty_facts(), "fields": {}})
        chat = ChatSession(user_id=user, case_id=case.id, title=title, **({"updated_at": updated_at} if updated_at else {}))
        session.add(chat)
        session.flush()
        return chat.id


def draft(session, chat_id, question="I need a divorce petition", reply="Please give the names of the parties."):
    with session.begin():
        repo = CaseRepository(session)
        repo.add_message(chat_id, "user", question)
        repo.add_message(chat_id, "assistant", reply)


def ask(session, chat_id, question="What is the rent?", answer="The rent is Rs. 18,500. [1]", user=ALICE, document=31):
    payload = {"answer": answer, "status": "answered", "confidence": "high", "partial": False, "refusal": None, "model": None, "trace_id": "t",
               "citations": [{"marker": 1, "chunk_id": 1, "document_id": document, "page_start": 2, "page_end": 2,
                              "quotes": ["QUOTED-SOURCE-TEXT lease clause"]}]}
    assert h.save_turn(session, user, chat_id, "ask", question, answer, payload)


def talk(session, chat_id, question="Limitation for a cheque complaint?", reply="One month from the cause of action.", user=ALICE):
    assert h.save_turn(session, user, chat_id, "chat", question, reply, None)


def listed(session, user=ALICE, scope=UNRESTRICTED, **kwargs):
    items, total = h.list_history(session, user, scope, **kwargs)
    return items, total


def titles(items):
    return [item["title"] for item in items]


# ---- the three kinds, and mixed conversations ------------------------------------------------------------------------------------------

def test_all_three_kinds_are_listed_and_a_mixed_conversation_keeps_every_kind(session):
    only_ask, only_chat, only_draft, mixed = (make_chat(session, title=name) for name in ("ask only", "chat only", "draft only", "mixed"))
    ask(session, only_ask)
    talk(session, only_chat)
    draft(session, only_draft)
    draft(session, mixed)
    ask(session, mixed)
    talk(session, mixed)
    make_chat(session, title="empty and never used")
    items, total = listed(session)
    by_title = {item["title"]: item for item in items}
    assert total == 4 and "empty and never used" not in by_title
    assert by_title["ask only"]["kinds"] == ["ask"] and by_title["chat only"]["kinds"] == ["chat"] and by_title["draft only"]["kinds"] == ["draft"]
    assert by_title["mixed"]["kinds"] == ["draft", "ask", "chat"]


def test_each_filter_finds_every_conversation_that_contains_that_kind(session):
    a, c, d, m = (make_chat(session, title=name) for name in ("ask only", "chat only", "draft only", "mixed"))
    ask(session, a), talk(session, c), draft(session, d)
    draft(session, m), ask(session, m), talk(session, m)
    h.set_pinned(session, ALICE, a, True)
    assert sorted(titles(listed(session, kind="ask")[0])) == ["ask only", "mixed"]
    assert sorted(titles(listed(session, kind="chat")[0])) == ["chat only", "mixed"]
    assert sorted(titles(listed(session, kind="draft")[0])) == ["draft only", "mixed"]
    assert titles(listed(session, kind="pinned")[0]) == ["ask only"]
    assert listed(session, kind="all")[1] == 4


# ---- search ----------------------------------------------------------------------------------------------------------------------------

def test_search_finds_titles_drafting_messages_questions_and_answers_and_says_where(session):
    t = make_chat(session, title="divorce_petition #4")
    q = make_chat(session, title="one")
    a = make_chat(session, title="two")
    d = make_chat(session, title="three")
    ask(session, q, question="What does Section 498A allege?", answer="Cruelty. [1]")
    ask(session, a, question="Who is the respondent?", answer="The respondent is Raman of Madurai. [1]")
    draft(session, d, question="My client lives in Vellore", reply="Noted.")
    talk(session, t, question="hello", reply="Hi")
    by = {term: listed(session, q=term)[0] for term in ("divorce petition", "498a", "raman", "vellore")}
    assert titles(by["divorce petition"]) == ["divorce_petition #4"] and by["divorce petition"][0]["matched_in"] == "title"  # underscores read as spaces
    assert titles(by["498a"]) == ["one"] and by["498a"][0]["matched_in"] == "question" and "498A" in by["498a"][0]["snippet"]
    assert titles(by["raman"]) == ["two"] and by["raman"][0]["matched_in"] == "answer" and "Raman" in by["raman"][0]["snippet"]
    assert titles(by["vellore"]) == ["three"] and by["vellore"][0]["matched_in"] == "question"


def test_every_search_word_must_be_found_and_wildcards_are_plain_characters(session):
    chat = make_chat(session)
    ask(session, chat, question="Rent for Door No. 14", answer="Rs. 18,500 per month. [1]")
    assert len(listed(session, q="rent 14")[0]) == 1
    assert listed(session, q="rent 99")[0] == []
    assert listed(session, q="%")[0] == [] and listed(session, q="_")[0] == [] and listed(session, q="r_nt")[0] == []


def test_the_quoted_source_text_and_the_storage_format_are_never_searched(session):
    chat = make_chat(session)
    ask(session, chat)
    assert listed(session, q="QUOTED-SOURCE-TEXT")[0] == []
    assert listed(session, q="ans")[0] == [] and listed(session, q="trace_id")[0] == [] and listed(session, q="citations")[0] == []


def test_a_user_with_restricted_document_access_cannot_search_document_answer_text(session):
    chat = make_chat(session)
    ask(session, chat, question="What is the rent?", answer="Rs. 18,500 per month. [1]")
    assert len(listed(session, q="18,500")[0]) == 1
    assert listed(session, q="18,500", scope=RESTRICTED)[0] == []  # the answer text is not searched for them...
    assert len(listed(session, q="rent", scope=RESTRICTED)[0]) == 1  # ...their own question still is


def test_a_search_works_together_with_a_kind_filter(session):
    both, ask_only = make_chat(session, title="a"), make_chat(session, title="b")
    ask(session, both, question="Section 498A?"), talk(session, both, question="498A limitation?")
    ask(session, ask_only, question="Section 498A again?")
    assert sorted(titles(listed(session, q="498a")[0])) == ["a", "b"]
    assert titles(listed(session, q="498a", kind="chat")[0]) == ["a"]


# ---- pagination and dates --------------------------------------------------------------------------------------------------------------

def test_pages_are_stable_newest_first_with_the_total_of_every_match(session):
    now = datetime.now(timezone.utc)
    for index in range(5):
        chat = make_chat(session, title=f"chat {index}", updated_at=now - timedelta(days=5 - index))
        talk(session, chat, question=f"question {index}")
    # the save above moved updated_at to now: put the order back from the titles by saving in order, so check the order is by activity
    first, total = listed(session, limit=2, offset=0)
    second, _ = listed(session, limit=2, offset=2)
    third, _ = listed(session, limit=2, offset=4)
    beyond, beyond_total = listed(session, limit=2, offset=10)
    assert total == 5 and [len(first), len(second), len(third)] == [2, 2, 1]
    assert titles(first + second + third) == ["chat 4", "chat 3", "chat 2", "chat 1", "chat 0"]  # saved in this order, so newest activity first
    assert beyond == [] and beyond_total == 5


def test_the_date_range_includes_the_start_and_excludes_the_end(session):
    base = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    ids = {}
    for offset, name in ((0, "mar10"), (1, "mar11"), (2, "mar12")):
        ids[name] = make_chat(session, title=name, updated_at=base + timedelta(days=offset))
        with session.begin():
            CaseRepository(session).add_message(ids[name], "user", "hello")  # a plain message does not move updated_at
    start, end = datetime(2026, 3, 11, 0, 0, tzinfo=timezone.utc), datetime(2026, 3, 12, 0, 0, tzinfo=timezone.utc)
    assert titles(listed(session, date_from=start)[0]) == ["mar12", "mar11"]
    assert titles(listed(session, date_to=end)[0]) == ["mar11", "mar10"]
    assert titles(listed(session, date_from=start, date_to=end)[0]) == ["mar11"]


# ---- pin, rename -----------------------------------------------------------------------------------------------------------------------

def test_pin_and_unpin_are_idempotent_and_leave_no_clutter(session):
    chat = make_chat(session)
    talk(session, chat)
    for _ in range(3):
        h.set_pinned(session, ALICE, chat, True)
    assert listed(session)[0][0]["pinned"] is True
    assert count(session, ChatMessage, chat_session_id=chat, content=h.PIN_EVENT) == 1
    h.set_pinned(session, ALICE, chat, False)
    h.set_pinned(session, ALICE, chat, False)
    assert listed(session)[0][0]["pinned"] is False


def test_rename_changes_the_existing_title_and_is_cleaned(session):
    chat = make_chat(session, title="old")
    talk(session, chat)
    h.rename(session, ALICE, chat, "  Rent   dispute \n at Door 14 ")
    assert listed(session)[0][0]["title"] == "Rent dispute at Door 14"
    with pytest.raises(ValueError):
        h.rename(session, ALICE, chat, "   ")
    assert listed(session)[0][0]["title"] == "Rent dispute at Door 14"


def test_a_fresh_chat_is_named_after_its_first_question_but_a_chosen_title_is_kept(session):
    fresh, named = make_chat(session, title="New chat"), make_chat(session, title="My own title")
    talk(session, fresh, question="What is the limitation for a cheque complaint?")
    talk(session, named, question="Something else")
    assert {i["title"] for i in listed(session)[0]} == {"What is the limitation for a cheque complaint?", "My own title"}


# ---- one user never sees another's history ---------------------------------------------------------------------------------------------

def test_another_users_conversation_is_invisible_and_untouchable(session):
    chat = make_chat(session, user=ALICE, title="alice private")
    ask(session, chat, question="secret client question", answer="secret answer [1]")
    assert listed(session, user=BOB) == ([], 0)
    assert listed(session, user=BOB, q="secret")[0] == []
    with pytest.raises(ChatNotFound):
        h.get_conversation(session, BOB, chat, UNRESTRICTED)
    for action in (lambda: h.rename(session, BOB, chat, "mine now"), lambda: h.set_pinned(session, BOB, chat, True), lambda: h.delete_conversation(session, BOB, chat)):
        with pytest.raises(ChatNotFound):
            action()
    assert h.save_turn(session, BOB, chat, "chat", "intruder", "x", None) is False  # nor can bob add to it
    assert titles(listed(session, user=ALICE)[0]) == ["alice private"]
    assert len(h.get_conversation(session, ALICE, chat, UNRESTRICTED)["turns"]) == 1


# ---- the conversation itself -----------------------------------------------------------------------------------------------------------

def test_a_conversation_opens_with_all_its_turns_in_order_and_complete_citations(session):
    chat = make_chat(session, title="mixed")
    draft(session, chat)
    ask(session, chat)
    talk(session, chat)
    h.set_pinned(session, ALICE, chat, True)
    opened = h.get_conversation(session, ALICE, chat, UNRESTRICTED)
    assert opened["pinned"] is True and opened["kinds"] == ["draft", "ask", "chat"]
    assert [t["kind"] for t in opened["turns"]] == ["draft", "ask", "chat"]
    assert opened["turns"][0]["reply"].startswith("Please give")
    citation = opened["turns"][1]["answer"]["citations"][0]
    assert citation["document_id"] == 31 and citation["page_start"] == 2 and citation["quotes"] == ["QUOTED-SOURCE-TEXT lease clause"]
    assert opened["turns"][2]["reply"].startswith("One month")


def test_opening_rechecks_document_access_and_hides_an_answer_with_a_lost_source(session, monkeypatch):
    chat = make_chat(session)
    ask(session, chat)
    talk(session, chat)
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: set())
    opened = h.get_conversation(session, ALICE, chat, RESTRICTED)
    assert opened["turns"][0]["answer"]["answer"] is None and "QUOTED-SOURCE-TEXT" not in str(opened["turns"][0])
    assert opened["turns"][1]["reply"].startswith("One month")


# ---- delete ----------------------------------------------------------------------------------------------------------------------------

def count(session, model, **where):
    with session.begin():
        return session.execute(select(func.count()).select_from(model).filter_by(**where)).scalar_one()


def case_of(session, chat_id) -> int:
    with session.begin():
        return session.get(ChatSession, chat_id).case_id


def test_deleting_a_question_and_answer_conversation_removes_its_blank_case_too(session):
    chat = make_chat(session)
    case_id = case_of(session, chat)
    ask(session, chat), talk(session, chat), h.set_pinned(session, ALICE, chat, True)
    h.delete_conversation(session, ALICE, chat)
    assert count(session, ChatSession, id=chat) == 0 and count(session, ChatMessage, chat_session_id=chat) == 0 and count(session, Case, id=case_id) == 0
    assert listed(session)[0] == []


def test_deleting_a_conversation_never_deletes_a_case_that_holds_facts(session):
    facts = {**cf.empty_facts(), "petitioner": {"name": "Meena"}}
    chat = make_chat(session, case_data={"facts": facts, "fields": {}})
    case_id = case_of(session, chat)
    draft(session, chat), ask(session, chat)
    h.delete_conversation(session, ALICE, chat)
    assert count(session, ChatSession, id=chat) == 0 and count(session, ChatMessage, chat_session_id=chat) == 0
    assert count(session, Case, id=case_id) == 1


def test_a_case_that_another_chat_still_uses_is_kept(session):
    chat = make_chat(session)
    case_id = case_of(session, chat)
    other = ChatSession(user_id=ALICE, case_id=case_id, title="second chat on the same case")
    with session.begin():
        session.add(other)
        session.flush()
    talk(session, chat)
    h.delete_conversation(session, ALICE, chat)
    assert count(session, Case, id=case_id) == 1 and count(session, ChatSession, id=other.id) == 1


# ---- the petition side never sees history rows -----------------------------------------------------------------------------------------

def test_history_rows_never_reach_the_petition_code(session):
    chat = make_chat(session)
    draft(session, chat, question="Petitioner Meena of Madurai", reply="Noted, Meena.")
    ask(session, chat, question="HISTORY-QUESTION", answer="HISTORY-ANSWER [1]")
    talk(session, chat, question="HISTORY-CHAT-QUESTION", reply="HISTORY-CHAT-REPLY")
    h.set_pinned(session, ALICE, chat, True)
    repo = CaseRepository(session)
    with session.begin():
        shown = repo.list_messages(chat)
    assert [m.role for m in shown] == ["user", "assistant"]  # what fact extraction and the prompts read
    detail = chat_service.get_chat_detail(session, ALICE, chat)
    assert [m.content for m in detail.messages] == ["Petitioner Meena of Madurai", "Noted, Meena."]
    with session.begin():
        prompt_history = _history(repo, chat, skip_id=-1)
    assert "HISTORY" not in prompt_history and "Meena" in prompt_history
    assert "HISTORY" not in detail.case.model_dump_json() and "HISTORY" not in str([m.content for m in detail.messages])
    assert detail.chat.title == "HISTORY-QUESTION"  # only the title (the history name of a fresh chat) shows; no message, answer or citation does


def test_a_chat_that_only_holds_history_is_not_empty_so_new_chat_never_reuses_it(session):
    chat = make_chat(session, user=BOB)
    talk(session, chat, user=BOB)
    with session.begin():
        assert chat not in CaseRepository(session).empty_chat_ids(BOB)
    fresh = chat_service.create_chat(session, BOB, None)
    assert fresh.id != chat


def test_clearing_a_chat_clears_its_history_rows_too_as_the_screen_already_does(session):
    chat = make_chat(session)
    draft(session, chat), ask(session, chat)
    chat_service.clear_chat(session, ALICE, chat)
    assert count(session, ChatMessage, chat_session_id=chat) == 0


def test_the_recorder_saves_through_the_real_function(session, monkeypatch):
    from contextlib import contextmanager

    from app.petition.api import template_deps

    @contextmanager
    def same_session():
        yield session

    monkeypatch.setattr(template_deps, "session_factory", lambda: (lambda: same_session()))
    chat = make_chat(session)
    assert h.record_turn(ALICE, str(chat), "chat", "Question?", "Reply.") is True
    assert h.record_turn(ALICE, str(chat + 10_000_000), "chat", "Question?", "Reply.") is False  # not an existing chat
    assert h.record_turn(BOB, str(chat), "chat", "Question?", "Reply.") is False  # not bob's chat
    assert h.record_turn(ALICE, None, "chat", "Question?", "Reply.") is False
    assert len(h.get_conversation(session, ALICE, chat, UNRESTRICTED)["turns"]) == 1


# ---- conversation context: ownership, access and the rows that may be read (Phase 1) ---------------------------------------------------------

def test_the_context_of_a_conversation_is_only_given_to_its_owner(session):
    chat = make_chat(session)
    ask(session, chat)
    assert h.load_context(session, ALICE, chat, UNRESTRICTED, 6)[0] == {"role": "user", "content": "What is the rent?"}
    assert h.load_context(session, BOB, chat, UNRESTRICTED, 6) == []  # someone else's chat, and a chat that does not exist
    assert h.load_context(session, ALICE, chat + 10_000, UNRESTRICTED, 6) == []


def test_a_mixed_conversation_gives_draft_ask_and_chat_turns_but_no_marker_rows(session):
    chat = make_chat(session)
    draft(session, chat)
    ask(session, chat)
    talk(session, chat)
    h.set_pinned(session, ALICE, chat, True)  # opens its own transaction
    with session.begin():
        repo = CaseRepository(session)
        repo.add_message(chat, "system", h.envelope("seen", upto=1))
        repo.add_message(chat, "system", h.envelope("share", token="t", shared=True))
    context = h.load_context(session, ALICE, chat, UNRESTRICTED, 6)
    assert [line["content"] for line in context if line["role"] == "user"] == ["I need a divorce petition", "What is the rent?", "Limitation for a cheque complaint?"]
    assert all('"k":' not in line["content"] for line in context)  # no envelope text
    assert [line["content"] for line in h.load_context(session, ALICE, chat, UNRESTRICTED, 1)] == ["Limitation for a cheque complaint?", "One month from the cause of action."]


def test_a_revoked_document_removes_the_answer_text_from_the_context_but_not_the_question(session):
    chat = make_chat(session)
    ask(session, chat, question="Who signed the lease?", answer="SECRET-LEASE-TEXT [1]", document=31)
    visible = h.load_context(session, ALICE, chat, UNRESTRICTED, 6)
    assert [line["role"] for line in visible] == ["user", "assistant"] and "SECRET-LEASE-TEXT" in visible[1]["content"]
    revoked = h.load_context(session, ALICE, chat, RESTRICTED, 6)  # RESTRICTED allows document 1 only
    assert revoked == [{"role": "user", "content": "Who signed the lease?"}]
