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


# ---- conversation context reaches the router (Phase 1) ---------------------------------------------------------------------------------------
CONTEXT = [{"role": "user", "content": "Who opposed the refund petition?"}, {"role": "assistant", "content": "The first accused, Rajan, opposed it."}]


def test_the_router_sees_the_recent_turns_only_when_there_are_some():
    seen = []
    classify("and the second accused?", False, ask_model=lambda prompt: seen.append(prompt) or "ASK", context=CONTEXT)
    assert seen[0].startswith("Recent conversation:\nUser: Who opposed the refund petition?\nAssistant: The first accused, Rajan, opposed it.")
    assert seen[0].endswith("Message:\nand the second accused?")
    seen.clear()
    classify("hii", False, ask_model=lambda prompt: seen.append(prompt) or "CHAT")  # first turn: the prompt is exactly what it was
    assert seen[0] == "Petition in progress: no.\nMessage:\nhii"
    seen.clear()
    classify("hii", False, ask_model=lambda prompt: seen.append(prompt) or "CHAT", context=[])
    assert seen[0] == "Petition in progress: no.\nMessage:\nhii"


def test_a_follow_up_is_told_apart_from_chat_by_the_model_and_the_rules_ignore_the_context():
    answers = {True: "ASK", False: "CHAT"}  # a fake router that says ASK only when the last answer was about their files
    router = lambda prompt: answers["Rajan" in prompt]  # noqa: E731
    assert classify("and the second accused?", False, ask_model=router, context=CONTEXT) == ("ask", "model")
    assert classify("thanks!", False, ask_model=lambda p: "CHAT", context=CONTEXT) == ("chat", "model")
    assert classify("hii", False, context=CONTEXT) == ("chat", "rules")  # no Claude: the fixed rules decide, as before
    assert classify("Who signed it?", False, ask_model=lambda p: "maybe", context=CONTEXT) == ("ask", "default")


def test_the_context_is_cut_short_and_never_logged(caplog):
    seen = []
    long = [{"role": "assistant", "content": "x" * 5000 + " Brontide"}] * 6
    classify("and then?", False, ask_model=lambda prompt: seen.append(prompt) or "ASK", context=long)
    assert seen[0].count("Assistant:") == 4 and "Brontide" not in seen[0] and "Brontide" not in caplog.text


def endpoint_client(monkeypatch, router, context, calls):
    import base64

    from app.api import chat_intent as api
    from app.api.auth import USERS
    from app.api.main import app
    from tests.asgi_client import Client
    monkeypatch.setattr(api, "claude_router", lambda: router)
    monkeypatch.setattr(api.answer_history, "recent_context", lambda *args: calls.append(args) or context)
    admin = next(name for name, user in USERS.items() if user["role"] == "admin")
    headers = {"Authorization": "Basic " + base64.b64encode(f"{admin}:test-password-not-default".encode()).decode()}
    return Client(app), headers, admin


def test_the_intent_api_reads_the_callers_own_saved_conversation(monkeypatch):
    seen, calls = [], []
    client, headers, admin = endpoint_client(monkeypatch, lambda prompt: seen.append(prompt) or "ASK", CONTEXT, calls)
    body = {"message": "and the second accused?", "conversation_id": "12"}
    assert client.post("/api/chat/intent", json=body, headers=headers).json() == {"intent": "ask", "source": "model"}
    assert calls[0][0] == admin and calls[0][1] == "12" and calls[0][3] == 2 and "Rajan" in seen[0]  # username, id from the request, 2 turns


def test_no_conversation_id_or_the_flag_off_means_the_old_behaviour(monkeypatch):
    seen, calls = [], []
    client, headers, _ = endpoint_client(monkeypatch, lambda prompt: seen.append(prompt) or "CHAT", CONTEXT, calls)
    client.post("/api/chat/intent", json={"message": "hii"}, headers=headers)
    monkeypatch.setenv("CHAT_CONVERSATION_CONTEXT", "false")
    client.post("/api/chat/intent", json={"message": "hii", "conversation_id": "12"}, headers=headers)
    assert calls == [] and all("Recent conversation" not in prompt for prompt in seen)  # the history was never even read


def test_a_conversation_that_is_not_the_callers_adds_no_context(monkeypatch):
    seen, calls = [], []
    client, headers, _ = endpoint_client(monkeypatch, lambda prompt: seen.append(prompt) or "CHAT", [], calls)  # recent_context gives [] for a stranger's chat
    assert client.post("/api/chat/intent", json={"message": "hii", "conversation_id": "99"}, headers=headers).status_code == 200
    assert "Recent conversation" not in seen[0]
    assert client.post("/api/chat/intent", json={"message": "hii", "conversation_id": "x" * 65}, headers=headers).status_code == 422


def test_the_reply_api_prefers_the_saved_conversation_and_falls_back_to_what_the_browser_sent(monkeypatch):
    from app.api import chat_intent as api
    sent = []
    client, headers, _ = endpoint_client(monkeypatch, None, CONTEXT, [])
    monkeypatch.setattr(api, "reply_full", lambda message, history, petition, **kw: sent.append(history) or ("ok", [], "model"))
    monkeypatch.setattr(api.answer_history, "record_turn", lambda *args, **kwargs: True)
    browser = [{"role": "user", "content": "from the browser"}]
    body = {"message": "thanks", "conversation_id": "12", "history": browser}
    assert client.post("/api/chat/reply", json=body, headers=headers).status_code == 200 and sent[-1] == CONTEXT
    monkeypatch.setattr(api.answer_history, "recent_context", lambda *args: [])  # nothing saved yet (or not theirs)
    client.post("/api/chat/reply", json=body, headers=headers)
    assert sent[-1] == [{"role": "user", "content": "from the browser"}]
    monkeypatch.setattr(api.answer_history, "recent_context", lambda *args: CONTEXT)
    monkeypatch.setenv("CHAT_CONVERSATION_CONTEXT", "false")
    client.post("/api/chat/reply", json=body, headers=headers)
    assert sent[-1] == browser  # disabled: exactly what it was before


# ---- Claude Ability: creating things is chat, and a changed artifact is recognised ----------------------------------------------------------
@pytest.mark.parametrize("message", [
    "Create a landing page for a made-up tea shop", "build me a tip calculator", "Write a python function to reverse a list",
    "Create a presentation about bail for new advocates", "make a PPT on cheque bounce basics", "draw an architecture diagram for a blog site",
    "generate a bar chart of these numbers", "Write a follow-up email to a client about a hearing", "Prepare a project report for the demo",
    "Research recent papers on retrieval augmented generation", "compare studies on legal text summarisation"])
def test_without_claude_the_fixed_rules_send_creation_requests_to_chat(message):
    assert by_rules(message, False) == ("chat", "chat")
    assert classify(message, False) == ("chat", "rules")


@pytest.mark.parametrize("message", ["I need a divorce petition", "Please prepare an anticipatory bail application for my client",
                                     "Draft a petition for maintenance", "மனு தயார் செய்யுங்கள்"])
def test_petition_requests_are_still_drafts(message):
    assert classify(message, False)[0] == "draft"


def test_the_router_prompt_knows_about_creation_requests_and_shows_a_generated_artifact_by_its_type_only():
    from app.services.chat_intent import CLASSIFY_SYSTEM, with_context
    for needle in ("web page", "presentation", "diagram", "chart", "report", "email", "papers", "make it blue"):
        assert needle in CLASSIFY_SYSTEM
    seen = []
    code = [{"role": "user", "content": "make a calculator"}, {"role": "assistant", "content": "Here it is.\n```artifact tool \"Tip\"\n<script>SECRET_CODE()</script>\n```"}]
    classify("make it blue", False, ask_model=lambda prompt: seen.append(prompt) or "CHAT", context=code)
    assert "Assistant: [generated a tool]" in seen[0] and "SECRET_CODE" not in seen[0] and seen[0].endswith("Message:\nmake it blue")
    assert with_context("p", [{"role": "assistant", "content": "plain text"}]).startswith("Recent conversation:\nAssistant: plain text")  # Phase 1 unchanged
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
