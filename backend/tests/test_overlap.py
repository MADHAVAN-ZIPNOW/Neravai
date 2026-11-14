"""Every chunk inside a section starts with the end of the chunk before it."""
from app.pipeline.chunker import ChunkLimits, Unit, assemble, chunk_section


def count(text: str) -> int:
    return len(text.split())


LIMITS = ChunkLimits(min_tokens=10, target_min=100, target_max=130, max_tokens=160, overlap_max=40)


def sentence(label: str, words: int = 60) -> str:
    return f"{label} " + " ".join(f"{label.lower()}{i}" for i in range(words - 1)) + "."


def chunk_texts(text: str):
    return [assemble(pieces) for pieces in chunk_section([Unit(text, 1)], count, LIMITS)]


def test_short_sentences_are_repeated_whole():
    text = " ".join(sentence(f"S{k}", 15) for k in range(30))
    chunks = chunk_texts(text)
    assert len(chunks) > 2
    for before, after in zip(chunks, chunks[1:]):
        first_word_of_next = after.split()[0]  # each sentence starts with a unique label (S7, S8, ...)
        assert first_word_of_next in before.split(), "the next chunk must open with a sentence from the end of the previous one"


def test_a_last_sentence_longer_than_the_limit_still_repeats_its_last_words():
    # 60-word sentences with a 40-token limit: before the fix nothing was repeated at all
    chunks = chunk_texts(" ".join(sentence(f"S{k}") for k in range(8)))
    assert len(chunks) >= 3
    for before, after in zip(chunks, chunks[1:]):
        repeated = after.split()[:40]
        assert repeated == before.split()[-40:], "the next chunk must open with the last 40 words of the one before"


def test_a_table_is_never_repeated():
    table = "| a | b |\n| 1 | 2 |"
    pieces = chunk_section([Unit(sentence("T", 120), 1), Unit(table, 1, is_table=True)], count, LIMITS)
    assert all(not p.overlap or not p.is_table for chunk in pieces for p in chunk)
