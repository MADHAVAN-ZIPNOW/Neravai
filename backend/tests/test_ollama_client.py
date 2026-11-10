import json
import logging
import urllib.error

import pytest

from app.core.ai_settings import (DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL, OLLAMA_TIMEOUT_SECONDS, ollama_base_url,
                                  ollama_model)
from app.services.ollama_client import OllamaBadResponse, OllamaClient, OllamaError, OllamaUnavailable
from app.services.ollama_prompt import EXTRACTION_PROMPT as EXTRACTION_PROMPT_FOR_TEST

ENGLISH_FACTS = {"petition_type": "divorce petition for cruelty", "jurisdiction": "Tamil Nadu", "language": "english",
                 "petitioner": {"full_name": "Meena", "age": 40, "address": None},
                 "respondent": {"full_name": "Ravi", "age": None, "address": None},
                 "marriage": {"date": "2010-03-15", "place": None}, "children": [], "grounds": ["cruelty"],
                 "reliefs_sought": ["divorce"], "grounds_facts_input": None, "missing_or_unclear_fields": ["address"]}
TAMIL_FACTS = {**ENGLISH_FACTS, "language": "tamil", "petitioner": {"full_name": "மீனா", "age": 40, "address": None},
               "respondent": {"full_name": "ரவி", "age": None, "address": None}}


def chat_reply(content) -> bytes:
    return json.dumps({"message": {"content": content if isinstance(content, str) else json.dumps(content)}}).encode()


class Transport:
    """Plays back canned answers; an Exception in the list is raised instead."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, url, body, timeout):
        self.calls.append({"method": method, "url": url, "body": json.loads(body) if body else None, "timeout": timeout})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def client(*answers) -> tuple[OllamaClient, Transport]:
    transport = Transport(*answers)
    return OllamaClient(transport=transport), transport


# 1 connection success
def test_defaults_match_the_documented_local_setup(monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert ollama_base_url() == DEFAULT_OLLAMA_BASE_URL == "http://localhost:11434"
    assert ollama_model() == DEFAULT_OLLAMA_MODEL == "qwen2.5:7b" and OLLAMA_TIMEOUT_SECONDS == 300


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434/")
    monkeypatch.setenv("OLLAMA_MODEL", "other:1b")
    assert OllamaClient().base_url == "http://host.docker.internal:11434" and OllamaClient().model == "other:1b"


def test_status_reports_a_running_server_with_the_model():
    tags = json.dumps({"models": [{"name": "qwen2.5:7b", "model": "qwen2.5:7b"}]}).encode()
    ollama, transport = client(tags)
    assert ollama.status() == {"reachable": True, "model": "qwen2.5:7b", "model_ready": True, "message": "ready"}
    assert transport.calls[0]["url"] == "http://localhost:11434/api/tags" and transport.calls[0]["timeout"] == 300


def test_status_tells_the_user_to_pull_a_missing_model():
    status = client(json.dumps({"models": [{"name": "llama3:8b"}]}).encode())[0].status()
    assert status["reachable"] and not status["model_ready"] and "ollama pull qwen2.5:7b" in status["message"]


# 2 connection failure
def test_a_down_server_gives_a_clear_error_after_one_retry():
    error = urllib.error.URLError("connection refused")
    ollama, transport = client(error, error)
    with pytest.raises(OllamaUnavailable) as caught:
        ollama.extract_case_facts("hello", {})
    assert "Ollama is not running at http://localhost:11434" in str(caught.value) and len(transport.calls) == 2


def test_a_temporary_failure_is_retried_once_and_then_works():
    ollama, transport = client(ConnectionResetError(), chat_reply(ENGLISH_FACTS))
    assert ollama.extract_case_facts("text", {}).petitioner.full_name == "Meena" and len(transport.calls) == 2


def test_status_never_raises_when_the_server_is_down():
    error = urllib.error.URLError("refused")
    status = client(error, error)[0].status()
    assert status["reachable"] is False and not status["model_ready"] and "not running" in status["message"]


def test_a_missing_model_says_how_to_install_it():
    error = urllib.error.HTTPError("http://x", 404, "not found", {}, None)
    with pytest.raises(OllamaUnavailable) as caught:
        client(error)[0].extract_case_facts("text", {})
    assert "ollama pull qwen2.5:7b" in str(caught.value)


def test_a_slow_model_is_not_retried():
    ollama, transport = client(TimeoutError())
    with pytest.raises(OllamaError):
        ollama.extract_case_facts("text", {})
    assert len(transport.calls) == 1


# 3 extraction from English input
def test_english_extraction_asks_for_json_and_returns_validated_facts():
    ollama, transport = client(chat_reply(ENGLISH_FACTS))
    facts = ollama.extract_case_facts("My name is Meena, I am 40. I married Ravi on 15 March 2010 in Tamil Nadu.", {})
    body = transport.calls[0]["body"]
    assert body["format"] == "json" and body["stream"] is False and body["model"] == "qwen2.5:7b"
    assert "Meena, I am 40" in body["messages"][0]["content"] and "YYYY-MM-DD" in body["messages"][0]["content"]
    assert (facts.petitioner.full_name, facts.petitioner.age, facts.marriage.date) == ("Meena", 40, "2010-03-15")
    assert facts.language == "english" and facts.petitioner.address is None


# 4 extraction from Tamil input
def test_tamil_extraction_keeps_the_text_as_it_is():
    text = "என் பெயர் மீனா. எனக்கு 40 வயது. கணவர் ரவி."
    ollama, transport = client(chat_reply(TAMIL_FACTS))
    facts = ollama.extract_case_facts(text, {})
    assert text in transport.calls[0]["body"]["messages"][0]["content"]
    assert (facts.petitioner.full_name, facts.respondent.full_name, facts.language) == ("மீனா", "ரவி", "tamil")


def test_existing_facts_are_sent_with_the_new_text():
    ollama, transport = client(chat_reply(ENGLISH_FACTS))
    ollama.extract_case_facts("new text", {"petitioner": {"full_name": "Meena"}})
    assert '"full_name":"Meena"' in transport.calls[0]["body"]["messages"][0]["content"]


def test_nulls_and_unknown_keys_are_tolerated():
    sloppy = {**ENGLISH_FACTS, "children": None, "grounds": None, "petitioner": None, "invented_key": 1}
    facts = client(chat_reply(sloppy))[0].extract_case_facts("x", {})
    assert facts.children == [] and facts.grounds == [] and facts.petitioner.full_name is None


# 5 invalid JSON: retry once with the validation error
def test_invalid_json_is_retried_once_with_the_error():
    ollama, transport = client(chat_reply("this is not json"), chat_reply(ENGLISH_FACTS))
    assert ollama.extract_case_facts("text", {}).petitioner.full_name == "Meena"
    retry = transport.calls[1]["body"]["messages"]
    assert retry[-1]["role"] == "user" and "invalid" in retry[-1]["content"] and retry[-2]["role"] == "assistant"


def test_an_impossible_date_is_a_validation_error_and_is_retried():
    bad = {**ENGLISH_FACTS, "marriage": {"date": "2010-13-45", "place": None}}
    ollama, transport = client(chat_reply(bad), chat_reply(ENGLISH_FACTS))
    assert ollama.extract_case_facts("text", {}).marriage.date == "2010-03-15"
    assert "marriage.date" in transport.calls[1]["body"]["messages"][-1]["content"]


def test_two_bad_answers_give_a_safe_error_and_log_no_raw_text(caplog):
    secret = "SECRET-CLIENT-NAME-XYZ"
    ollama, _ = client(chat_reply(f"not json {secret}"), chat_reply(f"still not json {secret}"))
    with caplog.at_level(logging.DEBUG), pytest.raises(OllamaBadResponse) as caught:
        ollama.extract_case_facts(f"my details {secret}", {})
    assert secret not in caplog.text and secret not in str(caught.value) and "rephrase" in str(caught.value)


def test_a_wrong_type_is_caught():
    bad = {**ENGLISH_FACTS, "petitioner": {"full_name": "Meena", "age": "forty"}}
    with pytest.raises(OllamaBadResponse):
        client(chat_reply(bad), chat_reply(bad))[0].extract_case_facts("x", {})


# draft_section
def test_draft_section_sends_only_the_given_facts_and_returns_the_text():
    ollama, transport = client(chat_reply("  Drafted text.  "))
    assert ollama.draft_section("Grounds", {"a": 1}, "One paragraph") == "Drafted text."
    prompt = transport.calls[0]["body"]["messages"][0]["content"]
    assert "NEEDS_INFORMATION" in prompt and "Do not invent" in prompt and "format" not in transport.calls[0]["body"]


# the real urllib transport, against a tiny local HTTP server that behaves like Ollama
def _fake_ollama_server(chat_content, models=("qwen2.5:7b",)):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return None

        def _send(self, payload):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send({"models": [{"name": m} for m in models]})

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self._send({"message": {"content": json.dumps(chat_content)}})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}", seen


def test_the_real_transport_talks_to_a_local_server():
    server, url, seen = _fake_ollama_server(TAMIL_FACTS)
    try:
        ollama = OllamaClient(base_url=url, timeout=5)
        assert ollama.status()["model_ready"] is True
        facts = ollama.extract_case_facts("என் பெயர் மீனா", {})
        assert facts.petitioner.full_name == "மீனா" and seen[0]["format"] == "json" and seen[0]["stream"] is False
        assert "என் பெயர் மீனா" in seen[0]["messages"][0]["content"]
    finally:
        server.shutdown()


def test_the_real_transport_reports_a_stopped_server():
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing is listening on this port now
    ollama = OllamaClient(base_url=f"http://127.0.0.1:{port}", timeout=2)
    with pytest.raises(OllamaUnavailable) as caught:
        ollama.extract_case_facts("hello", {})
    assert f"http://127.0.0.1:{port}" in str(caught.value)
    assert ollama.status()["reachable"] is False


# speed settings: the model stays loaded, the context is small and the answer is capped
def test_every_request_keeps_the_model_loaded_and_caps_the_answer():
    ollama, transport = client(chat_reply(ENGLISH_FACTS))
    ollama.extract_case_facts("text", {})
    body = transport.calls[0]["body"]
    assert body["keep_alive"] == "30m"
    assert body["options"] == {"temperature": 0, "num_ctx": 3072, "num_predict": 450}


def test_the_prompt_is_short_and_asks_for_one_line_of_json():
    ollama, transport = client(chat_reply(ENGLISH_FACTS))
    ollama.extract_case_facts("text", {})
    prompt = transport.calls[0]["body"]["messages"][0]["content"]
    assert "ONE line of compact JSON" in prompt and "separation_date" in prompt and len(prompt) < 1800


def test_only_known_facts_are_sent_back_to_the_model():
    ollama, transport = client(chat_reply(ENGLISH_FACTS))
    ollama.extract_case_facts("text", {"petitioner": {"full_name": "Meena", "age": None, "address": ""}, "children": [],
                                       "jurisdiction": None})
    assert 'KNOWN FACTS:\n{"petitioner":{"full_name":"Meena"}}' in transport.calls[0]["body"]["messages"][0]["content"]


def test_the_separation_date_is_read_and_checked():
    facts = client(chat_reply({**ENGLISH_FACTS, "separation_date": "2023-06-01"}))[0].extract_case_facts("x", {})
    assert facts.separation_date == "2023-06-01"
    with pytest.raises(OllamaBadResponse):
        bad = chat_reply({**ENGLISH_FACTS, "separation_date": "2023-13-45"})
        client(bad, bad)[0].extract_case_facts("x", {})


def test_a_short_answer_with_only_the_found_keys_is_accepted():
    """The model is told to leave out unknown keys (fewer words to write = faster); the schema must accept that."""
    ollama, _ = client(chat_reply({"petitioner": {"full_name": "Meena", "age": 40}, "marriage": {"date": "2010-03-15"}}))
    facts = ollama.extract_case_facts("x", {})
    assert (facts.petitioner.full_name, facts.marriage.date, facts.respondent.full_name, facts.children) == ("Meena", "2010-03-15", None, [])
    assert "Include ONLY the keys you found a value for" in EXTRACTION_PROMPT_FOR_TEST


def test_the_prompt_tells_the_model_to_keep_names_in_the_script_they_were_typed():
    assert "Tamil stays Tamil" in EXTRACTION_PROMPT_FOR_TEST and "Never translate or transliterate" in EXTRACTION_PROMPT_FOR_TEST
