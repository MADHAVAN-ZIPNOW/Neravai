"""Comparing the petitions of one batch: a sentence that enough of them carry is standard wording of that kind. A petition
keeps only hashes of its masked sentences for this, never text. Made-up sentences only."""
import re

from app.petition.builder.batch_compare import common_hashes, fingerprints, known_from_hashes, sentence_hash
from app.petition.builder.clauses import split_clause
from app.petition.builder.facts import collect
from app.petition.builder.model import Para, Segment
from app.petition.builder.registry import Registry

SHARED = "The petitioner submits that the respondent has been living apart and no reconciliation is possible between them."


def prints_of(*texts: str) -> list[str]:
    segment = Segment("clause_1", "clause", [Para(t) for t in texts])
    return fingerprints([segment], collect([segment], Registry()))


def test_a_hash_ignores_placeholder_names_and_numbering_and_is_none_for_a_short_line():
    assert sentence_hash("4. The wife left on {{event_date_1}} and never returned to the house.") == \
        sentence_hash("The wife left on {{separation_date}} and never returned to the house.")
    assert sentence_hash("Verified.") is None


def test_only_hashes_are_kept_never_the_text():
    digests = prints_of("1. " + SHARED, "2. The court fee of Rs. 500 has been paid on this petition by the petitioner.")
    assert digests and all(re.fullmatch(r"[0-9a-f]{16}", d) for d in digests)
    assert "petitioner" not in " ".join(digests)


def test_two_petitions_must_both_carry_a_sentence_for_it_to_be_common():
    a, b = prints_of("1. " + SHARED), prints_of("2. " + SHARED, "3. The respondent threw out the petitioner from the house.")
    common = common_hashes([a, b])
    assert sentence_hash(SHARED) in common and len(common) == 1


def test_half_of_ten_petitions_is_enough_and_one_petition_is_never_enough():
    carrying, others = prints_of("1. " + SHARED), prints_of("1. Some other long sentence about something quite different here.")
    assert sentence_hash(SHARED) in common_hashes([carrying] * 5 + [others] * 5)
    assert sentence_hash(SHARED) not in common_hashes([carrying] * 4 + [others] * 6)
    assert common_hashes([carrying]) == set()


def test_a_shared_sentence_is_kept_but_a_story_only_one_petition_has_is_not():
    common = common_hashes([prints_of("1. " + SHARED), prints_of("1. " + SHARED)])
    known = known_from_hashes(common)
    doubtful = "The parties are not able to continue the marriage and wish to be free of each other now."  # rules alone doubt it
    assert split_clause(SHARED, None, known).kept == SHARED
    assert split_clause(doubtful, None, known).kept == ""
    story = "On {{event_date_1}} the respondent beat the petitioner and threw her out of the house."
    assert split_clause(story, None, known).kept == ""
