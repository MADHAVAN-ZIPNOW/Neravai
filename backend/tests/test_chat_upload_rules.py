"""PBI 1939: the upload rules, the routing of a message when a document is ready, and the private-folder access rule."""
import pytest

from app.search.access import AccessScope, UNRESTRICTED, access_sql, private_owner_for, scope_for_user
from app.services import chat_upload_rules as rules
from app.services.chat_intent import by_rules, classify
from app.services.chat_uploads import private_prefix


def test_rules_list_types_and_limit(monkeypatch):
    monkeypatch.delenv("CHAT_UPLOAD_MAX_MB", raising=False)
    data = rules.rules()
    assert ".pdf" in data["extensions"] and ".exe" not in data["extensions"]
    assert data["max_mb"] == 20 and "20 MB" in data["messages"]["size"]


def test_limit_can_be_set_and_a_bad_value_falls_back(monkeypatch):
    monkeypatch.setenv("CHAT_UPLOAD_MAX_MB", "5")
    assert rules.max_bytes() == 5 * 1024 * 1024
    monkeypatch.setenv("CHAT_UPLOAD_MAX_MB", "abc")
    assert rules.max_bytes() == 20 * 1024 * 1024


@pytest.mark.parametrize("name", ["virus.exe", "archive.zip", "sheet.xlsx", "noextension"])
def test_unsupported_types_are_rejected_with_a_clear_message(name):
    with pytest.raises(rules.Rejection) as caught:
        rules.check_name_and_type(name)
    assert caught.value.status == 415 and ".pdf" in caught.value.message


def test_a_supported_name_is_cleaned_and_a_path_is_dropped():
    assert rules.check_name_and_type(r"..\..\evil/Notice 2024.PDF") == ("Notice 2024.PDF", ".pdf")


@pytest.mark.parametrize("name", ["", None, ".pdf"])
def test_a_missing_or_hidden_name_is_rejected(name):
    with pytest.raises(rules.Rejection) as caught:
        rules.check_name_and_type(name)
    assert caught.value.code in ("no_name", "type")


def test_rejection_statuses():
    assert rules.too_large().status == 413 and rules.empty_file().status == 422
    assert rules.duplicate().status == 409 and rules.chat_full().status == 409


# ---- routing ----

@pytest.mark.parametrize("message", ["Summarize this document", "What does the uploaded file say about rent?", "Who signed it?",
                                     "When is the hearing?"])
def test_with_a_ready_document_questions_go_to_the_document_answer(message):
    assert classify(message, False, has_documents=True) == ("ask", "rules")


def test_without_a_document_the_old_routing_is_unchanged():
    assert by_rules("Who signed it?", False) == (None, "ask")


@pytest.mark.parametrize("message,expected", [("What is anticipatory bail?", "chat"), ("hello", "chat"),
                                              ("I need a divorce petition", "draft")])
def test_general_talk_and_drafting_still_win_over_the_document(message, expected):
    assert classify(message, False, has_documents=True)[0] == expected


# ---- private folders ----

def test_private_prefix_is_a_safe_lower_case_folder():
    assert private_prefix("Asha K.") == "chat-uploads/asha-k"
    assert private_owner_for("Asha K.") == "asha-k"


def test_other_users_uploads_are_excluded_in_sql_even_for_admin():
    scope = AccessScope(unrestricted=True, private_owner="asha")
    sql, params = access_sql(scope)
    assert "a_private_root" in sql and params["a_private_own"] == "chat-uploads/asha"
    assert access_sql(UNRESTRICTED) == ("", {})  # internal tools keep the old behaviour


def test_python_check_matches_the_sql_rule():
    scope = AccessScope(unrestricted=True, private_owner="asha")
    mine = {"folder_path": "chat-uploads/asha/4/abc"}
    theirs = {"folder_path": "chat-uploads/ravi/4/abc"}
    assert scope.allows(1, mine) and not scope.allows(2, theirs)
    assert scope.allows(3, {"folder_path": "clients/raja"})
    assert not scope.allows(4, {"folder_path": "chat-uploads/ashaaa/1/x"})  # a longer name is not the same folder


def test_every_signed_in_user_gets_the_private_rule(monkeypatch):
    monkeypatch.delenv("SEARCH_ACCESS_RULES_JSON", raising=False)
    assert scope_for_user({"username": "Ravi", "role": "admin"}).private_owner == "ravi"
    assert scope_for_user({"username": "Ravi", "role": "viewer"}).private_owner == "ravi"
