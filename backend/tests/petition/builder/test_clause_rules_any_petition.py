"""The story-versus-standard-wording rules must work for every petition kind, not only divorce: a client's story is
removed, standard legal wording is kept, and a mixed clause is split. Made-up sentences only (no real case text)."""
import pytest

from app.petition.builder.clauses import split_clause

STORY_CLAUSES = [
    "On {{event_date_1}} the police arrested the petitioner at his house and remanded him to custody without telling his family.",
    "The tenant stopped paying rent from {{event_date_1}} and refused to vacate the premises despite repeated requests.",
    "The respondent dismissed the petitioner from service on {{event_date_1}} without any enquiry and withheld the wages.",
    "The cheque was presented on {{event_date_1}} and returned by the bank, and the accused ignored the notice.",
    "அவர் {{event_date_1}} அன்று வீட்டை விட்டு சென்றார் மற்றும் என்னை அடித்து துன்புறுத்தினார்.",
    "எதிர்மனுதாரர் {{event_date_1}} அன்று வாடகை கொடுக்க மறுத்து கடையை காலி செய்ய மறுத்தார்.",
    "The parties lived happily after the marriage and the petitioner treated the respondent with love and affection.",
    "திருமணம் நடைபெற்ற பிறகு மனுதாரர் எதிர்மனுதாரர் மீது அதிகமாக அன்புடனும் பாசத்துடனும் பழகி வந்துள்ளார்.",
]

STANDARD_CLAUSES = [
    "The petitioner undertakes to abide by all conditions that this Hon'ble Court may impose.",
    "This Hon'ble Court has jurisdiction to entertain this petition under Article 226 of the Constitution of India.",
    "The petitioner has no other alternative remedy and has not filed any other writ petition on the same cause.",
    "There is a prima facie case and the balance of convenience is in favour of the petitioner.",
    "The marriage between the parties was solemnized on {{marriage_date}} at {{marriage_place}} according to Hindu rites and customs.",
    "{{marriage_date}} அன்று திருமணம் நடைபெற்றது; பெரியவர்கள் திருமணம் செய்து வைத்தனர்.",
]


@pytest.mark.parametrize("text", STORY_CLAUSES)
def test_story_is_removed_for_any_petition_kind(text: str) -> None:
    assert split_clause(text, None).kept == ""


@pytest.mark.parametrize("text", STANDARD_CLAUSES)
def test_standard_wording_is_kept_for_any_petition_kind(text: str) -> None:
    assert split_clause(text, None).kept == text


def test_a_printed_page_number_is_not_kept_in_the_template() -> None:
    from app.petition.builder.assemble import PAGE_MARK

    assert PAGE_MARK.sub("", "This Hon'ble Court has jurisdiction. -5-") == "This Hon'ble Court has jurisdiction."
    assert PAGE_MARK.sub("", "Section 9 of the Act - 12 - applies") == "Section 9 of the Act - 12 - applies"


def test_a_long_passage_with_one_legal_word_is_not_kept_whole() -> None:
    long_story = ("The parties are living separately. " + "They quarrelled about money and the respondent shouted at the petitioner "
                  "every evening in front of the neighbours until the petitioner went to stay with relatives. " * 2)
    decision = split_clause(long_story, None)
    assert "quarrelled" not in decision.kept and decision.removed_sentences >= 1


def test_a_mixed_clause_keeps_only_the_standard_sentence() -> None:
    mixed = ("This Hon'ble Court has jurisdiction under Article 226 of the Constitution of India. "
             "On {{event_date_1}} the police arrested the petitioner and remanded him to custody.")
    decision = split_clause(mixed, None)
    assert "jurisdiction" in decision.kept and "arrested" not in decision.kept
    assert decision.removed_sentences == 1
