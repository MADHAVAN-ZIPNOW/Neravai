import json
import logging

import pytest

from app.petition.services.extraction_prompt import EXTRACTION_PROMPT as EXTRACTION_PROMPT_FOR_TEST
from app.petition.services.petition_llm_client import PetitionLlmBadResponse, PetitionLlmClient

ENGLISH_FACTS = {"petition_type": "divorce petition for cruelty", "jurisdiction": "Tamil Nadu", "language": "english",
                 "petitioner": {"full_name": "Meena", "age": 40, "address": None},
                 "respondent": {"full_name": "Ravi", "age": None, "address": None},
                 "marriage": {"date": "2010-03-15", "place": None}, "children": [], "grounds": ["cruelty"],
                 "reliefs_sought": ["divorce"], "grounds_facts_input": None, "missing_or_unclear_fields": ["address"]}
TAMIL_FACTS = {**ENGLISH_FACTS, "language": "tamil", "petitioner": {"full_name": "மீனா", "age": 40, "address": None},
               "respondent": {"full_name": "ரவி", "age": None, "address": None}}


def chat_reply(content) -> str:
    return content if isinstance(content, str) else json.dumps(content)


class Scripted(PetitionLlmClient):
    """A fake model: plays back canned replies and records every request. An Exception in the list is raised instead."""

    def __init__(self, *answers):
        super().__init__(model="test-model")
        self.answers, self.calls = list(answers), []

    def _chat(self, messages, json_mode):
        self.calls.append({"messages": [dict(m) for m in messages], "json_mode": json_mode})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Transport:
    """Keeps the tests below readable: `.calls[i]["body"]["messages"]` is the i-th request's messages."""

    def __init__(self, model):
        self.model = model

    @property
    def calls(self):
        return [{"body": {"messages": c["messages"], "format": "json" if c["json_mode"] else None}} for c in self.model.calls]


def client(*answers):
    model = Scripted(*answers)
    return model, Transport(model)


# a temporary or fatal model error reaches the caller unchanged
def test_a_model_error_is_not_swallowed():
    model, _ = client(RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        model.extract_case_facts("hello", {})


# 3 extraction from English input
def test_english_extraction_asks_for_json_and_returns_validated_facts():
    llm, transport = client(chat_reply(ENGLISH_FACTS))
    facts = llm.extract_case_facts("My name is Meena, I am 40. I married Ravi on 15 March 2010 in Tamil Nadu.", {})
    body = transport.calls[0]["body"]
    assert body["format"] == "json"
    assert "Meena, I am 40" in body["messages"][0]["content"] and "YYYY-MM-DD" in body["messages"][0]["content"]
    assert (facts.petitioner.full_name, facts.petitioner.age, facts.marriage.date) == ("Meena", 40, "2010-03-15")
    assert facts.language == "english" and facts.petitioner.address is None


# 4 extraction from Tamil input
def test_tamil_extraction_keeps_the_text_as_it_is():
    text = "என் பெயர் மீனா. எனக்கு 40 வயது. கணவர் ரவி."
    llm, transport = client(chat_reply(TAMIL_FACTS))
    facts = llm.extract_case_facts(text, {})
    assert text in transport.calls[0]["body"]["messages"][0]["content"]
    assert (facts.petitioner.full_name, facts.respondent.full_name, facts.language) == ("மீனா", "ரவி", "tamil")


def test_existing_facts_are_sent_with_the_new_text():
    llm, transport = client(chat_reply(ENGLISH_FACTS))
    llm.extract_case_facts("new text", {"petitioner": {"full_name": "Meena"}})
    assert '"full_name":"Meena"' in transport.calls[0]["body"]["messages"][0]["content"]


def test_nulls_and_unknown_keys_are_tolerated():
    sloppy = {**ENGLISH_FACTS, "children": None, "grounds": None, "petitioner": None, "invented_key": 1}
    facts = client(chat_reply(sloppy))[0].extract_case_facts("x", {})
    assert facts.children == [] and facts.grounds == [] and facts.petitioner.full_name is None


# 5 invalid JSON: retry once with the validation error
def test_invalid_json_is_retried_once_with_the_error():
    llm, transport = client(chat_reply("this is not json"), chat_reply(ENGLISH_FACTS))
    assert llm.extract_case_facts("text", {}).petitioner.full_name == "Meena"
    retry = transport.calls[1]["body"]["messages"]
    assert retry[-1]["role"] == "user" and "invalid" in retry[-1]["content"] and retry[-2]["role"] == "assistant"


def test_an_impossible_date_is_a_validation_error_and_is_retried():
    bad = {**ENGLISH_FACTS, "marriage": {"date": "2010-13-45", "place": None}}
    llm, transport = client(chat_reply(bad), chat_reply(ENGLISH_FACTS))
    assert llm.extract_case_facts("text", {}).marriage.date == "2010-03-15"
    assert "marriage.date" in transport.calls[1]["body"]["messages"][-1]["content"]


def test_two_bad_answers_give_a_safe_error_and_log_no_raw_text(caplog):
    secret = "SECRET-CLIENT-NAME-XYZ"
    llm, _ = client(chat_reply(f"not json {secret}"), chat_reply(f"still not json {secret}"))
    with caplog.at_level(logging.DEBUG), pytest.raises(PetitionLlmBadResponse) as caught:
        llm.extract_case_facts(f"my details {secret}", {})
    assert secret not in caplog.text and secret not in str(caught.value) and "rephrase" in str(caught.value)


def test_a_wrong_type_is_caught():
    bad = {**ENGLISH_FACTS, "petitioner": {"full_name": "Meena", "age": "forty"}}
    with pytest.raises(PetitionLlmBadResponse):
        client(chat_reply(bad), chat_reply(bad))[0].extract_case_facts("x", {})


def test_the_prompt_is_short_and_asks_for_one_line_of_json():
    llm, transport = client(chat_reply(ENGLISH_FACTS))
    llm.extract_case_facts("text", {})
    prompt = transport.calls[0]["body"]["messages"][0]["content"]
    assert "ONE line of compact JSON" in prompt and "separation_date" in prompt and len(prompt) < 1800


def test_only_known_facts_are_sent_back_to_the_model():
    llm, transport = client(chat_reply(ENGLISH_FACTS))
    llm.extract_case_facts("text", {"petitioner": {"full_name": "Meena", "age": None, "address": ""}, "children": [],
                                       "jurisdiction": None})
    assert 'KNOWN FACTS:\n{"petitioner":{"full_name":"Meena"}}' in transport.calls[0]["body"]["messages"][0]["content"]


def test_the_separation_date_is_read_and_checked():
    facts = client(chat_reply({**ENGLISH_FACTS, "separation_date": "2023-06-01"}))[0].extract_case_facts("x", {})
    assert facts.separation_date == "2023-06-01"
    with pytest.raises(PetitionLlmBadResponse):
        bad = chat_reply({**ENGLISH_FACTS, "separation_date": "2023-13-45"})
        client(bad, bad)[0].extract_case_facts("x", {})


def test_a_short_answer_with_only_the_found_keys_is_accepted():
    """The model is told to leave out unknown keys (fewer words to write = faster); the schema must accept that."""
    llm, _ = client(chat_reply({"petitioner": {"full_name": "Meena", "age": 40}, "marriage": {"date": "2010-03-15"}}))
    facts = llm.extract_case_facts("x", {})
    assert (facts.petitioner.full_name, facts.marriage.date, facts.respondent.full_name, facts.children) == ("Meena", "2010-03-15", None, [])
    assert "Include ONLY the keys you found a value for" in EXTRACTION_PROMPT_FOR_TEST


def test_the_prompt_tells_the_model_to_keep_names_in_the_script_they_were_typed():
    assert "Tamil stays Tamil" in EXTRACTION_PROMPT_FOR_TEST and "Never translate or transliterate" in EXTRACTION_PROMPT_FOR_TEST
