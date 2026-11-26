"""The chat decides by itself whether a message drafts a petition or asks the documents (no mode switch). Invented text only."""
import pytest

from app.services.chat_intent import by_rules, classify


@pytest.mark.parametrize("message, drafting, expected", [
    ("I need a divorce petition in the Family Court, Chennai.", False, "draft"),
    ("Please prepare an anticipatory bail application for my client", False, "draft"),
    ("Help me choose the right petition for my client.", False, "draft"),
    ("சென்னை குடும்ப நல நீதிமன்றத்தில் விவாகரத்து மனு வேண்டும்.", False, "draft"),
    ("When was the encroachment notice sent to the respondent?", False, "ask"),
    ("What monthly rent was payable for the shop at Door No. 14?", False, "ask"),
    ("எதிர்மனுதாரருக்கு அறிவிப்பு எப்போது அனுப்பப்பட்டது?", False, "ask"),
    ("Survey number 79-ன் extent என்ன?", False, "ask"),
    ("hii", False, "chat"),
    ("hi", True, "chat"),
    ("Thank you!", True, "chat"),
    ("வணக்கம்", False, "chat"),
    ("What is anticipatory bail?", False, "chat"),
    ("Explain section 13 of the Hindu Marriage Act", False, "chat"),
    ("What is the limitation period for a writ petition under Article 226?", False, "chat"),
    ("The petitioner is Meenakshi, aged 31, residing at 5 Gandhi Street, Vellore.", True, "draft"),
    ("They married on 10.06.2016 at Trichy and separated in 2020.", True, "draft"),
    ("மனுதாரர் பெயர் மீனாட்சி, வயது 31.", True, "draft"),
    ("What is the difference between bail and anticipatory bail?", False, "chat"),
    ("According to the documents, who is the landlord?", False, "ask"),
    ("What did the respondent say in the reply notice?", False, "ask"),
])
def test_clear_messages_are_decided_by_the_rules(message, drafting, expected):
    assert classify(message, drafting) == (expected, "rules")


def test_an_unclear_message_goes_to_the_model_and_falls_back_safely():
    message = "Who signed it?"  # about the files, or general?
    assert by_rules(message, False) == (None, "ask")
    assert classify(message, False, ask_model=lambda prompt: "DRAFT") == ("draft", "model")
    assert classify(message, False, ask_model=lambda prompt: "ASK.") == ("ask", "model")
    assert classify(message, False, ask_model=lambda prompt: "CHAT") == ("chat", "model")
    assert classify(message, False, ask_model=lambda prompt: "maybe") == ("ask", "default")

    def broken(prompt):
        raise ConnectionError("down")
    assert classify(message, False, ask_model=broken) == ("ask", "default")
    assert classify(message, False) == ("ask", "default")


def test_claude_decides_first_even_when_a_rule_would_match():
    assert classify("hii", False, ask_model=lambda prompt: "ASK") == ("ask", "model")
    assert classify("I need a divorce petition", False, ask_model=lambda prompt: "CHAT") == ("chat", "model")
    assert classify("hii", False, ask_model=lambda prompt: "??") == ("chat", "rules")  # no usable word: rules fallback


def test_the_model_prompt_says_whether_a_petition_is_in_progress_and_nothing_is_logged(caplog):
    seen = []
    classify("Tell me about the Brontide matter", False, ask_model=lambda prompt: seen.append(prompt) or "ASK")
    assert "Petition in progress: no" in seen[0] and "Brontide" in seen[0]
    assert "Brontide" not in caplog.text


def test_the_endpoint_needs_a_login_and_returns_the_intent():
    import base64

    from app.api.auth import USERS
    from app.api.main import app
    from tests.asgi_client import Client
    admin = next(name for name, user in USERS.items() if user["role"] == "admin")
    headers = {"Authorization": "Basic " + base64.b64encode(f"{admin}:test-password-not-default".encode()).decode()}
    client = Client(app)
    assert client.post("/api/chat/intent", json={"message": "x"}).status_code == 401
    response = client.post("/api/chat/intent", json={"message": "I need a divorce petition.", "drafting": False}, headers=headers)
    assert response.status_code == 200 and response.json() == {"intent": "draft", "source": "rules"}


@pytest.mark.parametrize("message, expected", [
    ("What is a writ of mandamus?", "chat"),  # general law: Claude's own knowledge (or the web), never the case documents
    ("What is the rent payable by the tenant in the agreement?", "ask"),  # the user's own files: always the documents
    ("When was the notice sent to the respondent?", "ask"),
])
def test_own_files_go_to_the_documents_and_general_law_goes_to_claude(message, expected):
    assert classify(message, False) == (expected, "rules")


def test_fast_mode_skips_the_model_for_clear_messages_but_not_for_unclear_ones():
    def never(prompt):
        raise AssertionError("the model must not be called")
    assert classify("What is anticipatory bail?", False, ask_model=never, fast=True) == ("chat", "rules")
    assert classify("hii", False, ask_model=never, fast=True) == ("chat", "rules")
    assert classify("Who signed it?", False, ask_model=lambda prompt: "CHAT", fast=True) == ("chat", "model")
