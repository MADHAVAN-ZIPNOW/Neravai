"""The real tokenizer (the cached e5 model tokenizer; skipped when its files are not mounted) and the fail-closed behaviour when they are missing."""
import os
from pathlib import Path

import pytest

from app.rag.context.tokens import HfTokenCounter, TokenizerUnavailable, find_tokenizer_file, token_counter, tokenizer_ready

TOKENIZER_DIR = os.environ.get("RAG_TOKENIZER_PATH", "/models/hub/models--intfloat--multilingual-e5-base")
needs_tokenizer = pytest.mark.skipif(find_tokenizer_file(TOKENIZER_DIR) is None, reason="tokenizer files are not available")
ENGLISH = "The petitioner filed a writ petition seeking refund of the court fee paid in the year 2020."
TAMIL = "மனுதாரர் நீதிமன்ற கட்டணத்தை திரும்பப் பெறக் கோரி 2020 ஆம் ஆண்டு மனு தாக்கல் செய்தார்."


@pytest.fixture(scope="module")
def counter():
    return token_counter(TOKENIZER_DIR)


@needs_tokenizer
def test_it_counts_real_tokens_for_english_and_tamil(counter):
    assert counter.count("") == 0
    assert 10 <= counter.count(ENGLISH) <= 30  # a word-count guess would say 16: the tokenizer says what the model will really read
    assert counter.count(TAMIL) > len(TAMIL.split())  # Tamil words split into several tokens
    assert counter.count(ENGLISH + " " + ENGLISH) > counter.count(ENGLISH)


@needs_tokenizer
def test_the_count_differs_from_naive_estimates_which_is_why_it_is_used(counter):
    assert counter.count(TAMIL) != len(TAMIL.split()) and counter.count(TAMIL) != len(TAMIL) // 3


@needs_tokenizer
@pytest.mark.parametrize("text", [ENGLISH * 6, TAMIL * 6, (ENGLISH + " " + TAMIL + "\n") * 4])
@pytest.mark.parametrize("limit", [1, 7, 25, 60])
def test_truncation_never_exceeds_the_limit_and_keeps_the_start(counter, text, limit):
    cut = counter.truncate(text, limit)
    assert counter.count(cut) <= limit and text.startswith(cut) and cut == cut.rstrip()


@needs_tokenizer
def test_truncation_leaves_short_text_alone_and_does_not_break_words(counter):
    assert counter.truncate(ENGLISH, 500) == ENGLISH and counter.truncate(ENGLISH, 0) == "" and counter.truncate("", 5) == ""
    cut = counter.truncate(ENGLISH * 3, 20)
    assert (ENGLISH * 3).startswith(cut) and (cut.endswith(tuple(ENGLISH.split())) or cut[-1] in ".,")  # ends on a whole word


def test_without_tokenizer_files_it_refuses_instead_of_estimating(tmp_path):
    with pytest.raises(TokenizerUnavailable):
        HfTokenCounter(str(tmp_path))
    with pytest.raises(TokenizerUnavailable):
        token_counter(str(tmp_path / "missing"))
    assert tokenizer_ready(str(tmp_path / "missing")) == "tokenizer_missing"


@needs_tokenizer
def test_tokenizer_ready_reports_ok_for_real_files_and_the_counter_is_loaded_once():
    assert tokenizer_ready(TOKENIZER_DIR) is None and token_counter(TOKENIZER_DIR) is token_counter(TOKENIZER_DIR)
