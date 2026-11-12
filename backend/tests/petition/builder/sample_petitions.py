"""Made-up petitions for the builder tests. Every name, date, address and number is invented."""
from app.petition.builder.model import ExtractedDocument, Para

ENGLISH_LINES = [
    ("IN THE COURT OF THE SUB JUDGE, MADURAI", True),
    ("HMOP.NO. 245 / 2024", True),
    ("P. Revathi, W/o. Karthik, aged 32 years, residing at No.5, Gandhi Street, Anna Nagar, Madurai - 625 020 ... Petitioner", False),
    ("Vs", True),
    ("S. Karthik, S/o. Murugan, aged 36 years, residing at No.12, Nehru Road, K.K. Nagar, Madurai - 625 021 ... Respondent", False),
    ("PETITION FILED BY THE PETITIONER UNDER SECTION 13(1)(ia) OF THE HINDU MARRIAGE ACT, 1955", True),
    ("I. PETITIONER:-", False),
    ("The Petitioner above named is residing at the address given above. Her counsel's address is: M/s. A. Lakshmi (Ms/1234/2010), "
     "Lakshmi Associates, 14, High Court Road, Madurai - 625 001", False),
    ("II. RESPONDENT:-", False),
    ("The Respondent above named is residing at the address given above.", False),
    ("1. The Petitioner submits that the marriage between the Petitioner and the Respondent was solemnized on 15.01.2015 at "
     "Sri Meenakshi Kalyana Mandapam, Madurai according to Hindu rites and customs in the presence of elders and relatives.", False),
    ("2. Out of the wedlock a female child named Aadhira was born on 20.03.2017.", False),
    ("3. After the marriage the Respondent started to harass the Petitioner demanding more money. On 10.05.2018 the Respondent "
     "beat the Petitioner in front of the neighbours and abused her in filthy language. He demanded Rs. 5,00,000/- from her parents.", False),
    ("4. On 12.08.2019 the Respondent threatened the Petitioner and drove her out of the matrimonial home. The Petitioner has been "
     "living with her parents at Madurai since then. The Respondent has refused to take her back.", False),
    ("5. The Petitioner and the Respondent are living separately from 12.08.2019 and there is no possibility of their living together.", False),
    ("6. The cause of action arose on 12.08.2019 when the Respondent drove out the Petitioner. The Hon'ble Court has jurisdiction "
     "to entertain this petition as the Petitioner resides within its territorial limits.", False),
    ("7. The Petitioner has not filed any other petition for the same relief before any court.", False),
    ("8. The Petitioner has paid a court fee of Rs. 500/- under the Tamil Nadu Court Fees and Suits Valuation Act.", False),
    ("PRAYER", True),
    ("It is therefore prayed that this Hon'ble Court may be pleased to dissolve the marriage solemnized on 15.01.2015 by a decree of "
     "divorce and to grant such other reliefs as the Court deems fit, and render justice.", False),
    ("VERIFICATION", True),
    ("I, the Petitioner above named, do hereby verify that the contents of the above petition are true to my knowledge and belief. "
     "Verified at Madurai on this 02.09.2024.", False),
    ("Place : Madurai", False),
    ("Date : 02.09.2024", False),
    ("LIST OF DOCUMENTS", True),
    ("S.No | Date | Document | Original/Copy", False),
    ("1 | 15.01.2015 | Marriage invitation | Original", False),
    ("2 | 20.03.2017 | Birth certificate of the child | Certified copy", False),
    ("Counsel for the Petitioner", False),
]


def english_document() -> ExtractedDocument:
    paras = []
    for index, (text, centered) in enumerate(ENGLISH_LINES):
        table = bool(text.count(" | ") >= 3)
        paras.append(Para(text, 1 + index // 14, centered, table=table))
    return ExtractedDocument(paras, 3, "docx")


FACTS_IN_ENGLISH = ["Revathi", "Karthik", "Murugan", "Gandhi Street", "Nehru Road", "625 020", "625 021", "15.01.2015", "20.03.2017",
                    "10.05.2018", "12.08.2019", "02.09.2024", "Meenakshi", "Aadhira", "5,00,000", "Lakshmi", "1234/2010", "245", "Madurai"]


TAMIL_SECRETS = ["ரேவதி", "கார்த்திக்", "முருகன்", "காந்தி தெரு", "நேரு சாலை", "கல்யாண மண்டபம்", "ஆதிரா", "மதுரை", "லட்சுமி", "1234/2010",
                 "2015", "05.01.2020", "12.08.2019", "ஐந்து லட்சம்", "சுந்தரம்"]


def tamil_document() -> ExtractedDocument:
    """The v1.2 divorce template filled with made-up Tamil facts, as the firm's real petitions look."""
    from datetime import date, timedelta

    from app.petition.services.template_renderer import Paragraph, Table, render
    from tests.petition.assistant_helpers import complete_case_data, definition

    data = complete_case_data()
    data["facts"].update({
        "petitioner": {"full_name": "ரேவதி", "age": 32, "address": "5, காந்தி தெரு, அண்ணா நகர், மதுரை - 625020"},
        "respondent": {"full_name": "கார்த்திக்", "age": 36, "address": "12, நேரு சாலை, கே.கே. நகர், மதுரை - 625021"},
        "marriage": {"date": "2015-01-15", "place": "ஸ்ரீ மீனாட்சி கல்யாண மண்டபம், மதுரை"},
        "children": [{"name": "ஆதிரா", "date_of_birth": "2017-03-20", "gender": "female"}],
        "grounds_facts_input": "திருமணத்திற்குப் பின் எதிர்மனுதாரர் மனுதாரரை அடித்து துன்புறுத்தினார்.\n"
                               "கடந்த 10.05.2018 அன்று அக்கம் பக்கத்தினர் முன்னிலையில் மனுதாரரை திட்டி அவமானப்படுத்தினார்.\n"
                               "கடந்த 12.08.2019 அன்று மனுதாரரை வீட்டை விட்டு வெளியேற்றினார்."})
    data["fields"].update({
        "court_city": "மதுரை", "petitioner_parentage_long": "கார்த்திக் மனைவி", "respondent_parentage_long": "முருகன் குமாரர்",
        "petitioner_parentage_short": "க/பெ. கார்த்திக்", "respondent_parentage_short": "த/பெ. முருகன்",
        "advocate_name": "ஏ. லட்சுமி", "advocate_enrolment_number": "Ms/1234/2010", "counsel_firm_name": "லட்சுமி அசோசியேட்ஸ்",
        "counsel_firm_address": "14, உயர்நீதிமன்ற சாலை, மதுரை", "separation_date": "2019-08-12",
        "petitioner_residence_locality": "அண்ணா நகர்", "cause_of_action_summary": "கடந்த 12.08.2019 அன்று பிரிந்த காலம் முதலும்",
        "court_fee_amount": 500, "signing_date": (date.today() + timedelta(days=30)).isoformat(), "signing_place": "மதுரை",
        "documents": [{"serial_number": 1, "document_date": "2015-01-15", "document_name": "திருமண அழைப்பிதழ்",
                       "document_type": "original"},
                      {"serial_number": 2, "document_date": None, "document_name": "குடும்ப அட்டை", "document_type": "photocopy"}]})
    result = render(definition(), data, date.today())
    paras, page = [], 1
    for block in result.blocks:
        if isinstance(block, Table):
            paras += [Para(" | ".join(row), page, False, table=True) for row in block.rows]
        else:
            centered = block.section in ("court_heading", "party_block", "petition_title", "counsel_backing_page")
            paras.append(Para(block.text, 2 if block.section == "counsel_backing_page" else page, centered))
    return ExtractedDocument(paras, page, "docx")
