"""PBI 1939 (attach and ask): a document attached in a chat is read straight into memory and given to Claude as text.
No database, no ingestion pipeline, no disk: the database lookup (is this the caller's chat) and the usage event are replaced here."""
import io
from types import SimpleNamespace

import pytest

from app.services import chat_upload_rules as rules
from app.services import chat_uploads, general_chat

TEXT = "The petitioner Raja filed the suit on 12.03.2024 for recovery of rent. " * 10


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    chat_uploads._held.clear()
    owners = {1: "asha", 2: "asha", 3: "ravi"}

    def own_chat(username, chat_id):
        if owners.get(chat_id) != username:
            raise chat_uploads.ChatNotFound()

    monkeypatch.setattr(chat_uploads, "_own_chat", own_chat)
    monkeypatch.setattr(chat_uploads, "record_event", lambda *a, **k: None)
    monkeypatch.setattr(chat_uploads, "detect_kind", lambda data: "txt")
    monkeypatch.setattr(chat_uploads, "extract", lambda data: SimpleNamespace(paras=[SimpleNamespace(text=data.decode())], warnings=[]))
    yield
    chat_uploads._held.clear()


def attach(chat_id=1, name="notice.txt", text=TEXT, user="asha"):
    return chat_uploads.save_upload(user, chat_id, name, io.BytesIO(text.encode()))


def test_an_attached_document_is_ready_at_once_and_its_text_is_kept():
    attach()
    [item] = chat_uploads.list_uploads("asha", 1)
    assert item["status"] == "ready" and item["progress"] == 100 and item["file_name"] == "notice.txt"
    assert chat_uploads.documents_for_prompt("asha", 1) == [("notice.txt", TEXT.strip())]


def test_nothing_is_visible_in_another_chat_or_to_another_user():
    attach(chat_id=1)
    assert chat_uploads.list_uploads("asha", 2) == []
    with pytest.raises(chat_uploads.ChatNotFound):
        chat_uploads.documents_for_prompt("ravi", 1)  # chat 1 is asha's
    with pytest.raises(chat_uploads.ChatNotFound):
        attach(chat_id=1, user="ravi")


def test_the_same_file_twice_is_refused_and_a_chat_holds_ten():
    attach()
    with pytest.raises(rules.Rejection) as caught:
        attach()
    assert caught.value.code == "duplicate"
    for number in range(rules.MAX_FILES_PER_CHAT - 1):
        attach(name=f"f{number}.txt", text=TEXT + str(number))
    with pytest.raises(rules.Rejection) as caught:
        attach(name="extra.txt", text=TEXT + "extra")
    assert caught.value.code == "limit"


def test_a_wrong_type_an_empty_file_and_a_big_file_are_refused(monkeypatch):
    with pytest.raises(rules.Rejection) as caught:
        attach(name="virus.exe")
    assert caught.value.status == 415
    with pytest.raises(rules.Rejection) as caught:
        attach(text="")
    assert caught.value.code == "empty"
    monkeypatch.setenv("CHAT_UPLOAD_MAX_MB", "1")
    with pytest.raises(rules.Rejection) as caught:
        attach(text="x" * (1024 * 1024 + 1))
    assert caught.value.code == "size"
    assert chat_uploads.list_uploads("asha", 1) == []  # a refused file leaves nothing


def test_an_unreadable_file_gives_one_clear_message(monkeypatch):
    def unreadable(data):
        raise chat_uploads.UnsupportedFile("Very little text could be read from the file.")
    monkeypatch.setattr(chat_uploads, "extract", unreadable)
    with pytest.raises(rules.Rejection) as caught:
        attach()
    assert caught.value.status == 422 and "Very little text" in caught.value.message


def test_a_long_document_is_cut_and_the_user_is_told(monkeypatch):
    monkeypatch.setattr(chat_uploads, "MAX_DOC_CHARS", 50)
    attach()
    [item] = chat_uploads.list_uploads("asha", 1)
    assert item["message"] and "first 50 characters" in item["message"]
    assert len(chat_uploads.documents_for_prompt("asha", 1)[0][1]) == 50


def test_documents_are_forgotten_after_the_idle_time(monkeypatch):
    attach()
    clock = [chat_uploads.time.monotonic() + chat_uploads.IDLE_SECONDS + 1]
    monkeypatch.setattr(chat_uploads.time, "monotonic", lambda: clock[0])
    assert chat_uploads.documents_for_prompt("asha", 1) == []


def test_questions_are_counted_without_storing_their_text():
    attach()
    chat_uploads.record_question("asha", 1)
    [item] = chat_uploads.list_uploads("asha", 1)
    assert item["questions"] == 1 and item["last_asked_at"]


def test_a_reply_with_documents_puts_them_in_the_prompt_and_turns_web_search_off(monkeypatch):
    monkeypatch.setenv("CHAT_WEB_SEARCH", "true")
    seen = {}

    def fake_query(prompt, options):
        seen["prompt"], seen["options"] = prompt, options

    monkeypatch.setattr(general_chat, "run_sync", lambda run, prompt, options, timeout: (fake_query(prompt, options), [])[1])
    monkeypatch.setattr(general_chat, "final_result", lambda received: SimpleNamespace(result="It is a rent suit.", stop_reason=None))
    monkeypatch.setattr(general_chat, "subscription_options", lambda model, system, effort, tools, max_turns: {"system": system, "tools": tools})
    answer, source = general_chat.reply_with_source("Summarise this", [], None, documents=[("notice.txt", TEXT)])
    assert (answer, source) == ("It is a rent suit.", "model")
    assert "[Attached document: notice.txt]" in seen["prompt"] and "recovery of rent" in seen["prompt"]
    assert seen["options"]["tools"] == () and "attached" in seen["options"]["system"]


def test_the_documents_in_one_prompt_are_capped(monkeypatch):
    monkeypatch.setattr(general_chat, "MAX_DOCUMENTS_CHARS", 100)
    block = general_chat.documents_block([("a.txt", "a" * 80), ("b.txt", "b" * 80)])
    assert block.count("a") >= 80 and "[...document cut here...]" in block and block.count("b") < 80 + 10
