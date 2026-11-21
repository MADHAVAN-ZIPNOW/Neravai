"""A5 step 4: conservative, code-only context compression."""
from app.rag.models import RagContext, RagRequest
from app.rag.quality import compression
from app.rag.quality.compression import compress, sentences
from app.rag.quality.eval.corpus import SCHEDULE
from app.rag.quality.settings import QualitySettings
from app.rag.query.models import SufficiencyResult
from app.rag.verification.text import normalize
from tests.rag_answer_helpers import FakeLlm, ask, candidate, claim, model_json, scope, service, settings

QUESTION = "When was the encroachment notice sent?"
CHUNK = ("MOST RESPECTFULLY SHEWETH that the petition is filed in good faith. "
         "The weather was pleasant that week and the village fair went on as usual. "
         "The encroachment notice was sent on 12.03.2023 by registered post. "
         "The petitioner relies on section 13 of the Hindu Marriage Act and claims Rs. 4,500 in W.P. No. 1234 of 2024. "
         "Many people attended the gathering near the temple tank. "
         "I do hereby verify that the contents are true to the best of my knowledge.")
ON = settings(quality=QualitySettings(compression_enabled=True))


def test_irrelevant_filler_and_boilerplate_are_removed_and_marked_as_gaps():
    result = compress(CHUNK, QUESTION)
    assert result.changed and result.removed == 4
    assert result.text == ("[...] The encroachment notice was sent on 12.03.2023 by registered post. The petitioner relies on section 13 of the Hindu "
                           "Marriage Act and claims Rs. 4,500 in W.P. No. 1234 of 2024. [...]")


def test_every_kept_sentence_is_an_original_sentence_word_for_word():
    kept = [s for s in compress(CHUNK, QUESTION).text.split("[...]") if s.strip()]
    originals = [normalize(s) for s in sentences(CHUNK)]
    for piece in kept:
        for sentence in sentences(piece.strip()):
            assert normalize(sentence) in originals  # nothing invented, nothing reworded


def test_dates_case_numbers_sections_statutes_amounts_and_parties_survive_even_when_off_topic():
    text = compress(CHUNK, "What did the village fair look like?").text
    for kept in ("12.03.2023", "W.P. No. 1234 of 2024", "section 13", "Hindu Marriage Act", "Rs. 4,500", "petitioner"):
        assert kept in text


def test_a_protected_conflict_sentence_is_never_removed():
    filler = "Many people attended the gathering near the temple tank."
    assert filler not in compress(CHUNK, QUESTION).text
    assert filler in compress(CHUNK, QUESTION, protected=[filler]).text


def test_tables_short_chunks_and_unremovable_chunks_are_left_alone():
    assert compress(SCHEDULE, QUESTION).text == SCHEDULE
    short = "The weather was pleasant. The fair went on."
    assert compress(short, QUESTION).text == short  # fewer than three sentences
    relevant = "The encroachment notice was sent. The notice was sent by post. The notice was sent on time."
    assert compress(relevant, QUESTION).text == relevant  # everything matters: nothing to remove


def test_any_failure_falls_back_to_the_original(monkeypatch):
    monkeypatch.setattr(compression, "sentences", lambda text: 1 / 0)
    assert compress(CHUNK, QUESTION).text == CHUNK and not compress(CHUNK, QUESTION).changed


def test_compression_is_off_by_default():
    assert QualitySettings().compression_enabled is False
    llm = FakeLlm(model_json())
    ask(service((candidate(1, CHUNK),), llm), QUESTION)
    assert "village fair" in llm.calls[0][0][1]["content"]


# ---- in the answer path ----

def run(question=QUESTION, chunks=(candidate(1, CHUNK, section="FACTS", pages=(2, 3)),), config=ON, llm=None, sufficiency=None):
    svc = service(chunks, llm or FakeLlm(model_json()), config=config)
    ctx = RagContext(request=RagRequest(question=question), scope=scope())
    return svc, svc.runner.run(ctx)


def test_the_compressed_source_keeps_its_identity_and_the_original_text():
    _, ctx = run()
    (item,) = ctx.evidence.items
    assert item.compressed and item.original_text == CHUNK and "village fair" not in item.text
    assert (item.chunk_id, item.page_start, item.page_end, item.section_title, item.document_id) == (1, 2, 3, "FACTS", 1)


def test_compression_lowers_token_use_and_stays_within_the_budget():
    _, plain = run(config=settings())
    _, small = run()
    assert small.evidence.evidence_tokens < plain.evidence.evidence_tokens <= plain.evidence.budget_tokens


def test_the_sentence_needed_for_the_answer_stays_and_can_be_cited():
    good = claim("The notice was sent on 12.03.2023.", ["S1"], "The encroachment notice was sent on 12.03.2023 by registered post.")
    result = ask(service((candidate(1, CHUNK),), FakeLlm(model_json([good])), config=ON), QUESTION)
    assert result.status == "answered" and result.citations[0].quotes == ["The encroachment notice was sent on 12.03.2023 by registered post."]


def test_a_quote_that_joins_text_across_a_compression_gap_is_rejected():
    joined = claim("The notice was sent on 12.03.2023.", ["S1"], "registered post. [...] The petitioner relies")
    across = claim("The notice was sent on 12.03.2023.", ["S1"], "sent on 12.03.2023 by registered post. The petitioner relies on section 13")
    assert ask(service((candidate(1, CHUNK),), FakeLlm(model_json([joined])), config=ON), QUESTION).answer is None
    assert ask(service((candidate(1, CHUNK),), FakeLlm(model_json([across])), config=ON), QUESTION).answer is not None  # adjacent in the original


def test_conflict_sentences_found_by_sufficiency_are_kept_through_compression():
    a = ("The weather was pleasant. The review application was heard on 10.01.2024 before the First Bench. The fair went on. "
         "Many people came to the temple.")
    b = "The review application was heard on 15.01.2024 before the Second Bench and adjourned."
    svc, ctx = run("On which date was the review application heard?", (candidate(1, a, document_id=1), candidate(2, b, document_id=2)))
    assert ctx.sufficiency.decision == "conflicting"
    first = next(i for i in ctx.evidence.items if i.chunk_id == 1)
    assert "heard on 10.01.2024" in first.text and "weather" not in first.text
    assert "15.01.2024" not in first.text  # the other side's sentence is protected in ITS chunk, never copied into this one


def test_sentences_never_break_inside_case_numbers_abbreviations_or_dates():
    from app.rag.quality.sentences import split_sentences
    text = ("Filed in W.P. No. 1234 of 2024 by Thiru. Rajan. The fee of Rs. 4,500 was paid on 12.03.2023. See O.S. No. 5 of 2020 and Sec. 13. "
            "இது ஒரு வாக்கியம். The next one.")
    assert split_sentences(text) == ["Filed in W.P. No. 1234 of 2024 by Thiru. Rajan.", "The fee of Rs. 4,500 was paid on 12.03.2023.",
                                     "See O.S. No. 5 of 2020 and Sec. 13.", "இது ஒரு வாக்கியம்.", "The next one."]


def test_a_sentence_that_answers_the_question_is_kept_even_without_any_legal_entity():
    text = ("The weather was pleasant that week. The compound wall was painted bright blue by the workers. Many people came to the fair. "
            "The temple tank was full.")
    result = compress(text, "What colour was the compound wall painted?")
    assert "The compound wall was painted bright blue by the workers." in result.text and "weather" not in result.text and result.changed
