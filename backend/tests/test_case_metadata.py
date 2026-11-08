from app.pipeline.case_metadata import (case_numbers, chunk_facts, classify_document, court_name, document_date,
                                        extract_document_facts, folder_facts, parties)

PETITION = """IN THE COURT OF THE PRINCIPAL DISTRICT JUDGE, TIRUPPUR
O.S. No. 123 of 2023
S. Manikandan ... Petitioner
Vs
V. Rajeswari ... Respondent
PETITION UNDER ORDER 39 RULE 1 AND 2 CPC
Dated this 23rd day of January 2024
"""


def test_document_type_from_heading_then_file_name():
    assert classify_document(PETITION, "x.docx") == "petition"
    assert classify_document("VAKALAT I, S. Manikandan do hereby appoint", "x.pdf") == "vakalat"
    assert classify_document("COUNTER AFFIDAVIT filed by the respondent", "x.pdf") == "counter_affidavit"
    assert classify_document("", "DEED OF SALE DEED Karukkampalayam.pdf") == "sale_deed"
    assert classify_document("மனு தாக்கல்", "a.docx") == "petition"
    assert classify_document("nothing recognisable here", "random.pdf") == "other"


def test_case_numbers_are_normalised_and_deduplicated():
    text = "O.S.No.12/2021 and again O.S. No. 12 of 2021 and Crl.O.P. No. 456 of 22 and W.P.(MD) No. 5 of 2020"
    assert case_numbers(text) == ["OS 12/2021", "CRLOP 456/2022", "WP 5/2020"]
    assert case_numbers("as no. 5 of 2020") == []  # lower-case words are not a case number


def test_court_is_read_from_the_top_of_the_page():
    assert "PRINCIPAL DISTRICT JUDGE" in court_name(PETITION)
    assert court_name("no court here") is None


def test_parties_from_text_and_from_file_name():
    found = parties(PETITION, "x.docx")
    assert found["petitioner"] == "S. Manikandan"
    assert found["respondent"] == "V. Rajeswari"
    named = parties("", "AS_6_LAKSHMANAN VS IDHAYACHANDRAN_REOPEN PETITION.pdf")
    assert named == {"petitioner": "LAKSHMANAN", "respondent": "IDHAYACHANDRAN"}
    assert parties("plain text only", "letter.docx") == {"petitioner": None, "respondent": None}


def test_party_names_come_from_the_start_of_the_block_not_the_address():
    text = ("IN THE HIGH COURT OF JUDICATURE AT MADRAS\nO.S. No. 41 of 2014\n"
            "S. Manikandan,\nS/o. Subramani, residing at No. 5, Gandhi Road, Cuddalore Dist, Pin: 607 805. ... Petitioner\n"
            "Vs\nTmt. V. Murugan, S/o. Veeravanniayan,\nNo. 2 Main Road, Cuddalore ... Respondent\nPETITION")
    found = parties(text, "x.docx")
    assert found == {"petitioner": "S. Manikandan", "respondent": "V. Murugan"}


def test_an_address_is_never_taken_for_a_party():
    text = "Cuddalore Dist, Pin : 607 805. ... Petitioner\nVs\nThe Chairman, Board ... Respondent"
    assert parties(text, "x.docx")["petitioner"] is None  # empty beats wrong


def test_title_says_whether_it_came_from_the_heading_or_only_the_file_name():
    heading = extract_document_facts([PETITION], "p.docx", "")
    assert heading["petition_title_source"] == "heading"
    named = extract_document_facts(["just some words with no heading at all"], "Sankar Rathika Petition.pdf", "")
    assert named["petition_title"] == "Sankar Rathika Petition" and named["petition_title_source"] == "file_name"


def test_heading_decides_the_document_type_not_a_later_mention():
    page = ("PETITION FILED UNDER ORDER IX RULE 9 R/W SECTION 151\nThe petitioner files this together with an "
            "affidavit in support.")
    assert extract_document_facts([page], "x.pdf", "")["document_type"] == "petition"


def test_misspelt_role_word_does_not_stay_in_the_name():
    text = ("O.S. No. 5 of 2020\nMinor. Valli, rep. by Umamageshwari  Appeallants/\nVs\nIdhayachandran  Respondent\n")
    found = parties(text, "x.pdf")
    assert found["petitioner"] == "Minor. Valli" and found["respondent"] == "Idhayachandran"


def test_more_document_kinds_are_recognised():
    assert classify_document("To\nThe Sub Inspector of Police", "x.docx") == "letter"
    assert classify_document("", "PARAMESHWARAN HMOP COUNTER.pdf") == "counter_statement"
    assert classify_document("", "new aridas thanasettlemnt.docx") == "other"  # a typo no list can guess
    assert classify_document("", "family settlement.docx") == "settlement_deed"


def test_dates_in_common_formats():
    assert document_date("Dated this 23rd day of January 2024") == "2024-01-23"
    assert document_date("on 05.11.2023 at Tiruppur") == "2023-11-05"
    assert document_date("January 7, 2022") == "2022-01-07"
    assert document_date("31.02.2023") is None  # not a real date
    assert document_date("no date") is None


def test_folder_levels():
    facts = folder_facts("court files/case files/aridas court work/a.aridas advocate/other cases")
    assert facts["client_folder"] == "aridas court work" and facts["case_folder"] == "other cases"
    assert folder_facts("") == {"folder_parts": [], "client_folder": None, "case_folder": None}


def test_document_facts_bundle_every_field():
    facts = extract_document_facts([PETITION], "petition.docx", "court files/case files/aridas court work")
    assert facts["document_type"] == "petition" and facts["case_number"] == "OS 123/2023" and facts["case_year"] == 2023
    assert facts["document_date"] == "2024-01-23" and facts["petitioner"] == "S. Manikandan"
    assert "PETITION UNDER ORDER 39" in facts["petition_title"]
    empty = extract_document_facts([], "scan.pdf", "")
    assert empty["document_type"] == "other" and empty["case_number"] is None and empty["case_numbers"] == []


def test_every_stored_chunk_gets_document_and_chunk_facts():
    from app.db.chunks_repo import chunk_metadata

    document = extract_document_facts([PETITION], "petition.docx", "court files/case files/aridas court work")
    chunk = {"chunk_index": 0, "start_page": 1, "end_page": 1, "token_count": 20, "content_hash": "h",
             "content": "The petitioner S. Manikandan prays that this Court may be pleased to grant relief."}
    metadata = chunk_metadata({"file_name": "petition.docx", **document}, chunk)
    assert metadata["case_number"] == "OS 123/2023" and metadata["court"].startswith("IN THE COURT")
    assert metadata["language"] == "english" and metadata["has_table"] is False and metadata["id_number_flags"] == []
    assert metadata["document_type"] == "petition" and metadata["chunk_index"] == 0


def test_chunk_language_table_and_id_flags():
    assert chunk_facts("The court held that the petitioner is entitled")["language"] == "english"
    assert chunk_facts("நீதிமன்றம் மனுவை ஏற்றுக்கொண்டது")["language"] == "tamil"
    assert chunk_facts("court மனு held பத்திரம் that")["language"] == "mixed"
    table = "a | b | c\n1 | 2 | 3"
    assert chunk_facts(table)["has_table"] is True and chunk_facts("one | two")["has_table"] is False
    assert chunk_facts("Aadhaar 2345 6789 0123 and PAN ABCDE1234F")["id_number_flags"] == ["aadhaar_number", "pan_number"]
    assert chunk_facts("nothing personal")["id_number_flags"] == []
