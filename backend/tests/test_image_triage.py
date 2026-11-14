from app.pipeline import image_triage

LETTER = ("To the Principal District Judge Tiruppur. Sir, I S. Manikandan residing at Tiruppur hereby submit that the "
          "respondent has not paid the amount due and request that this petition be taken on file and notice issued " * 2)


def test_readable_document_text_is_a_document():
    verdict = image_triage.decide(LETTER, words=45, confidence=0.82)
    assert verdict.kind == "document" and "45 readable words" in verdict.reason


def test_photo_with_a_few_junk_words_is_held_as_a_photo():
    verdict = image_triage.decide("a ob ee", words=3, confidence=0.4)
    assert verdict.kind == "photo" and "3 readable word" in verdict.reason


def test_low_confidence_text_is_not_trusted_as_a_document():
    assert image_triage.decide(LETTER, words=45, confidence=0.40).kind == "photo"


def test_identity_cards_stay_held_even_though_they_have_text():
    card = "Government of India Unique Identification Authority of India Aadhaar 2345 6789 0123 Name DOB 01/01/1990"
    verdict = image_triage.decide(card, words=25, confidence=0.9)
    assert verdict.kind == "id_card"


def test_a_long_petition_that_quotes_an_aadhaar_number_is_still_a_document():
    long_petition = LETTER + " Aadhaar number 2345 6789 0123 of the petitioner is produced as proof of address. " * 3
    assert image_triage.decide(long_petition, words=150, confidence=0.8).kind == "document"


def test_classify_uses_the_reader_and_records_the_numbers():
    verdict = image_triage.classify_image("x.jpg", reader=lambda path: (LETTER, 60, 0.9))
    assert verdict.kind == "document" and verdict.as_dict()["words"] == 60 and verdict.as_dict()["confidence"] == 0.9
