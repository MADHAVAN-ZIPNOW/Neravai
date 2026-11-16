"""Comparing a new petition with stored templates of the same kind: wording they share is kept; wording only the new
petition has is judged on its own (lawyer-written legal text stays, a client's story goes). Made-up text only."""
from app.petition.builder.clauses import split_clause
from app.petition.builder.known_wording import KnownWording
from app.petition.builder.match import Candidate

STORED = Candidate(1, "tn_divorce_english", "1.0", None, [
    ("clause_3", "3. The parties have been living separately since {{separation_date}} and there is no possibility of "
                 "reconciliation between them, hence this petition.\n4. The petitioner has not filed any similar petition earlier.")])


def known() -> KnownWording:
    return KnownWording([STORED])


def test_a_sentence_with_the_same_wording_is_known_even_with_other_variable_names():
    same = "The parties have been living separately since {{event_date_9}} and there is no possibility of reconciliation between them, hence this petition."
    assert known()(same) and known()("5. " + same)


def test_a_different_sentence_is_not_known():
    assert not known()("The respondent threw the petitioner out of the house and refused to return the gold jewellery.")


def test_very_short_lines_are_never_evidence():
    assert not known()("Verified.") and len(known()) == 2


def test_a_known_sentence_is_kept_even_when_the_rules_alone_would_doubt_it():
    sentence = "The parties live apart since {{event_date_1}} and nobody wishes to continue the marriage."
    stored = KnownWording([Candidate(2, "t", "1.0", None, [("c", sentence)])])
    assert split_clause(sentence, None).kept == ""  # unknown to the rules, and no model: treated as story
    assert split_clause(sentence, None, stored).kept == sentence  # a stored template has it: kept


def test_new_legal_wording_is_kept_even_though_no_stored_template_has_it():
    new_legal = ("The petitioner submits that this Hon'ble Court has territorial jurisdiction to entertain this petition under "
                 "Article 226 of the Constitution of India since the cause of action arose within its limits and the petitioner has no "
                 "other alternative and efficacious remedy available in law for the relief now prayed for in this petition.")
    assert split_clause(new_legal, None, known()).kept == new_legal


def test_story_is_removed_even_when_stored_templates_exist():
    story = "On {{event_date_1}} the respondent beat the petitioner and threw her out of the house."
    assert split_clause(story, None, known()).kept == ""
