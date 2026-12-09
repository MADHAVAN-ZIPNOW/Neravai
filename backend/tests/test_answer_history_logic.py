"""Answer History: the pure parts (envelope format, ids, titles, snippets, turn building, the document-access recheck). No database."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.petition.services import case_facts as cf
from app.search.access import UNRESTRICTED, AccessScope
from app.services import answer_history as h


def row(id_: int, role: str, content: str, minute: int = 0):
    return SimpleNamespace(id=id_, role=role, content=content, created_at=datetime(2026, 11, 26, 10, minute, tzinfo=timezone.utc))


def ask_row(id_: int, question: str, answer: dict, minute: int = 0):
    return row(id_, "system", h.envelope("ask", q=question, a=answer.get("answer"), ans=answer), minute)


def answer_with(*document_ids: int) -> dict:
    return {"answer": "The rent is Rs. 18,500. [1]", "status": "answered", "confidence": "high", "partial": False, "refusal": None, "model": None,
            "trace_id": "t1", "citations": [{"marker": i + 1, "chunk_id": d * 10, "document_id": d, "page_start": 2, "page_end": 2, "quotes": ["Rs. 18,500"]}
                                            for i, d in enumerate(document_ids)]}


# ---- the envelope ----------------------------------------------------------------------------------------------------------------------

def test_the_kind_can_be_found_by_the_prefix_the_sql_uses():
    for kind, like in (("ask", h.ASK_LIKE), ("chat", h.CHAT_LIKE)):
        assert h.envelope(kind, q="x", a="y", ans=None).startswith(like.rstrip("%"))
    assert h.envelope("pin", pinned=True) == h.PIN_EVENT
    assert h.PIN_EVENT.startswith(h.PIN_LIKE.rstrip("%"))


def test_tamil_text_is_stored_as_tamil_not_as_escapes():
    text = h.envelope("chat", q="மனு எப்போது?", a="பதில்")
    assert "மனு எப்போது?" in text and "\\u" not in text
    assert h.parse_envelope(text)["q"] == "மனு எப்போது?"


def test_only_a_version_one_envelope_is_read():
    assert h.parse_envelope('{"v":1,"k":"ask","q":"x"}')["k"] == "ask"
    for bad in ("not json", "[]", '{"v":2,"k":"ask"}', '{"v":1}', '{"v":1,"k":5}'):
        assert h.parse_envelope(bad) is None


@pytest.mark.parametrize("value,expected", [("12", 12), (" 7 ", 7), ("0", 0), ("p-3", None), ("-1", None), ("1.5", None), ("", None), (None, None),
                                            ("9" * 19, None), ("١٢", None), ("abc", None)])
def test_a_conversation_id_is_the_chat_id_in_digits(value, expected):
    assert h.parse_id(value) == expected


def test_a_title_comes_from_the_first_question():
    assert h.title_from("  What   is\nthe rent? ") == "What is the rent?"
    long = h.title_from("word " * 40)
    assert len(long) <= 60 and long.endswith("…")


# ---- search text -----------------------------------------------------------------------------------------------------------------------

def test_markers_do_not_count_as_text_and_a_snippet_surrounds_the_match():
    assert h.plain("Rent is Rs. 18,500. [1][2] Paid monthly [3]") == "Rent is Rs. 18,500. Paid monthly"
    snippet = h.snippet_around("a " * 100 + "Section 498A applies here " + "b " * 100, ["498a"])
    assert "Section 498A applies here" in snippet and snippet.startswith("…") and snippet.endswith("…")
    assert h.snippet_around("nothing relevant", ["498a"]) is None


def test_search_words_are_split_lowered_and_capped():
    assert h.search_terms("  Section   498A ") == ["section", "498a"]
    assert len(h.search_terms(" ".join(str(i) for i in range(50)))) == h.MAX_TERMS


# ---- deleting: which cases may go ------------------------------------------------------------------------------------------------------

def case(**fields):
    base = {"template_id": None, "petition_type": None, "case_data": {"facts": cf.empty_facts(), "fields": {}}}
    return SimpleNamespace(**{**base, **fields})


def test_only_a_blank_case_may_be_deleted_with_its_chat():
    assert h.case_is_blank(case(), has_documents=False)
    assert h.case_is_blank(case(case_data={}), has_documents=False)
    assert not h.case_is_blank(case(), has_documents=True)  # a generated petition
    assert not h.case_is_blank(case(template_id=4), has_documents=False)
    assert not h.case_is_blank(case(petition_type="divorce"), has_documents=False)
    assert not h.case_is_blank(case(case_data={"facts": {**cf.empty_facts(), "petitioner": {"name": "Meena"}}}), has_documents=False)
    assert not h.case_is_blank(case(case_data={"fields": {"court": "Family Court"}}), has_documents=False)


# ---- turns -----------------------------------------------------------------------------------------------------------------------------

def test_turns_pair_drafting_messages_and_keep_stored_answers_in_order():
    turns = h.build_turns([
        row(1, "user", "I need a divorce petition", 0), row(2, "assistant", "Please give the names", 1),
        ask_row(3, "What is the rent?", answer_with(31), 2),
        row(4, "system", h.envelope("chat", q="Limitation period?", a="One month."), 3),
        row(5, "system", h.PIN_EVENT, 4),
        row(6, "user", "Petitioner Meena", 5),
        row(7, "system", "not json at all", 6),
    ])
    assert [(t["kind"], t["question"]) for t in turns] == [("draft", "I need a divorce petition"), ("ask", "What is the rent?"),
                                                           ("chat", "Limitation period?"), ("draft", "Petitioner Meena")]
    assert turns[0]["reply"] == "Please give the names" and turns[0]["at"].minute == 0
    assert turns[1]["answer"]["citations"][0]["document_id"] == 31 and turns[1]["reply"] is None
    assert turns[2]["reply"] == "One month." and turns[2]["answer"] is None
    assert turns[3]["reply"] is None  # a question still waiting for its reply


# ---- document access, rechecked on every read ------------------------------------------------------------------------------------------

def stored(*document_ids: int):
    return [{"id": "m1", "kind": "ask", "at": None, "question": "q", "answer": answer_with(*document_ids), "reply": None, "error": None},
            {"id": "m2", "kind": "chat", "at": None, "question": "q", "answer": None, "reply": "free text", "error": None}]


def test_an_answer_is_kept_when_every_cited_document_is_still_allowed(monkeypatch):
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: set(ids))
    turns = h.apply_access(stored(31, 32), UNRESTRICTED)
    assert turns[0]["answer"]["answer"].startswith("The rent") and len(turns[0]["answer"]["citations"]) == 2


def test_one_lost_source_hides_the_whole_answer_text_and_every_quote(monkeypatch):
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: {31})
    turns = h.apply_access(stored(31, 32), AccessScope(document_ids=(31,)))
    hidden = turns[0]["answer"]
    assert hidden["answer"] is None and hidden["citations"] == [] and hidden["refusal"]["reason"] == h.HIDDEN_REASON
    assert "Rs. 18,500" not in str(hidden)
    assert turns[1]["reply"] == "free text"  # a general reply cites nothing


def test_an_answer_with_no_citations_is_never_hidden(monkeypatch):
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: set())
    turns = h.apply_access(stored(), AccessScope())
    assert turns[0]["answer"]["answer"].startswith("The rent")


def test_the_access_check_uses_no_database_when_the_answer_is_clear(monkeypatch):
    def no_database():
        raise AssertionError("the database must not be used")
    monkeypatch.setattr(h, "db", no_database)
    assert h.allowed_document_ids(UNRESTRICTED, [1, 2]) == {1, 2}
    assert h.allowed_document_ids(AccessScope(), [1, 2]) == set()  # deny everything: fails closed
    assert h.allowed_document_ids(AccessScope(document_ids=(1,)), []) == set()


def test_the_check_asks_the_database_with_the_same_rule_every_search_uses(monkeypatch):
    seen = {}

    class Conn:
        def execute(self, sql, params):
            seen["sql"], seen["params"] = sql, params
            return SimpleNamespace(fetchall=lambda: [{"document_id": 31}])

    class Ctx:
        def __enter__(self):
            return Conn()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(h, "db", lambda: Ctx())
    assert h.allowed_document_ids(AccessScope(document_ids=(31, 32)), [31, 99]) == {31}
    assert "FROM document_chunks c" in seen["sql"] and "c.document_id = ANY(%(a_documents)s)" in seen["sql"]
    assert seen["params"]["ids"] == [31, 99]


# ---- conversation context for Claude (Phase 1) -----------------------------------------------------------------------------------------------

def test_the_context_is_the_last_turns_as_plain_lines_oldest_first():
    rows = [row(1, "user", "I need a divorce petition"), row(2, "assistant", "Please give the names."), ask_row(3, "What is the rent?", answer_with(31), 1),
            row(4, "system", h.envelope("chat", q="Limitation for a cheque complaint?", a="One month."), 2)]
    turns = h.build_turns(rows)
    assert h.context_from_turns(turns, 6) == [
        {"role": "user", "content": "I need a divorce petition"}, {"role": "assistant", "content": "Please give the names."},
        {"role": "user", "content": "What is the rent?"}, {"role": "assistant", "content": "The rent is Rs. 18,500. [1]"},
        {"role": "user", "content": "Limitation for a cheque complaint?"}, {"role": "assistant", "content": "One month."}]
    assert [line["content"] for line in h.context_from_turns(turns, 1)] == ["Limitation for a cheque complaint?", "One month."]
    assert h.context_from_turns(turns, 0) == []


def test_pin_share_and_read_markers_never_become_context():
    rows = [ask_row(1, "What is the rent?", answer_with(31)), row(2, "system", h.PIN_EVENT), row(3, "system", h.envelope("seen", upto=1)),
            row(4, "system", h.envelope("share", token="abc", shared=True)), row(5, "system", "not an envelope at all")]
    lines = h.context_from_turns(h.build_turns(rows), 6)
    assert lines == [{"role": "user", "content": "What is the rent?"}, {"role": "assistant", "content": "The rent is Rs. 18,500. [1]"}]


def test_an_answer_whose_source_was_revoked_keeps_only_its_question(monkeypatch):
    monkeypatch.setattr(h, "allowed_document_ids", lambda scope, ids: {31})  # document 32 is no longer open to this user
    rows = [ask_row(1, "What is the rent?", answer_with(31)), ask_row(2, "Who signed the lease?", {**answer_with(32), "answer": "SECRET-LEASE-TEXT [1]"}, 1)]
    lines = h.context_from_turns(h.apply_access(h.build_turns(rows), AccessScope(document_ids=(31,))), 6)
    assert {"role": "user", "content": "Who signed the lease?"} in lines and "SECRET-LEASE-TEXT" not in str(lines) and "32" not in str(lines)
    assert {"role": "assistant", "content": "The rent is Rs. 18,500. [1]"} in lines


def test_a_refused_answer_and_long_text_are_handled():
    refusal = {**answer_with(), "answer": None, "status": "insufficient", "refusal": {"reason": "no source", "next_steps": []}}
    lines = h.context_from_turns(h.build_turns([ask_row(1, "q" * 900, refusal)]), 6)
    assert lines == [{"role": "user", "content": "q" * h.CONTEXT_QUESTION_CHARS}]
    long_answer = h.context_from_turns(h.build_turns([ask_row(2, "q", {**answer_with(31), "answer": "a" * 3000})]), 6)
    assert len(long_answer[1]["content"]) == h.CONTEXT_ANSWER_CHARS


def test_recent_context_never_raises_and_never_touches_the_database_for_a_bad_id(monkeypatch):
    from app.petition.api import template_deps

    def broken():
        raise RuntimeError("database down: SECRET-TEXT")
    monkeypatch.setattr(template_deps, "session_factory", broken)
    for bad in (None, "", "p-3", "-1", "abc"):
        assert h.recent_context("alice", bad, UNRESTRICTED, 6) == []
    assert h.recent_context("alice", "5", UNRESTRICTED, 0) == []
    assert h.recent_context("alice", "5", UNRESTRICTED, 6) == []  # a database failure is "no context", not an error


def test_the_newest_artifact_stays_whole_in_the_context_and_other_answers_are_cut_as_before():
    page = '```artifact page "Tip"\n' + "<p>x</p>" * 1500 + "\n```"
    older = '```artifact page "Old"\n' + "y" * 3000 + "\n```"
    rows = [row(1, "system", h.envelope("chat", q="make an old page", a=older)), row(2, "system", h.envelope("chat", q="make a tip page", a=page), 1),
            row(3, "system", h.envelope("chat", q="and a long chat", a="w" * 3000), 2)]
    lines = h.context_from_turns(h.build_turns(rows), 6)
    assistant = [line["content"] for line in lines if line["role"] == "assistant"]
    assert len(assistant[0]) == h.CONTEXT_ANSWER_CHARS and len(assistant[2]) == h.CONTEXT_ANSWER_CHARS  # not the newest artifact: the Phase 1 cut
    assert assistant[1] == page.strip()  # the newest artifact is complete
    only_text = h.context_from_turns(h.build_turns([rows[2]]), 6)
    assert len(only_text[1]["content"]) == h.CONTEXT_ANSWER_CHARS
