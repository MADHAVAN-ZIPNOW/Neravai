"""Gaps that the first run on real petitions showed (made-up text only): titles written without a space after them,
party lines sitting in the court heading, a case-number line like 'STC.NO.', and a title that does not name the kind."""
from app.petition.builder.identify import identify
from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.names import find_people
from app.petition.builder.pipeline import build_template


def build(lines: list[tuple[str, bool]]):
    doc = ExtractedDocument([Para(text, 1, centred) for text, centred in lines], 1, "docx")
    return build_template(doc, "t", None, lambda kind, language: [], set(), lambda *args: None)


def test_a_name_after_a_title_is_found_with_or_without_a_space():
    for text in ("Mr.Ramesh Kumar,", "Mr. Ramesh Kumar,", "Mrs.Latha Devi,", "Thiru.Mohan,", "Dr.Anand Raj,"):
        found = find_people(text)
        assert found and text[found[0].start:found[0].end][0].isupper(), text
    assert find_people("The Drawing was filed in the Msc department.") == []


def test_party_lines_in_the_court_heading_are_masked_even_without_a_clear_party_block():
    outcome = build([("IN THE COURT OF THE JUDICIAL MAGISTRATE, SALEM", True), ("STC.NO. / 2024", True),
                     ("Mr.Ramesh Kumar,", False), ("S/o. Palani,", False), ("---- Complainant", False), ("-vs-", False),
                     ("Mr.Suresh Babu,", False), ("S/o. Murugan,", False), ("---- Accused", False),
                     ("COMPLAINT UNDER SECTION 138 OF THE NEGOTIABLE INSTRUMENTS ACT", True),
                     ("The accused issued a cheque and it was returned for want of funds, and the notice was not honoured.", False)])
    text = "\n".join(s["cleaned_template_text"] for s in outcome.document["document_structure"])
    assert [w for w in ("Ramesh", "Suresh", "Palani", "Murugan") if w in text] == []


def test_the_kind_is_read_from_the_text_when_the_title_does_not_name_it():
    body = ("The complainant states that the accused issued a cheque. The cheque was dishonoured on presentation and a legal notice "
            "was sent. The accused failed to pay, so this complaint is filed under section 138 of the Negotiable Instruments Act.")
    identity = identify("COMPLAINT", "IN THE COURT OF THE JUDICIAL MAGISTRATE", body)
    assert identity.petition_type == "cheque_dishonour" and identity.petition_type_confidence == 0.5
    assert any("read from its text" in note for note in identity.notes)


def test_a_text_that_never_names_a_kind_stays_unrecognised():
    assert identify("PETITION", "IN THE COURT", "The petitioner prays for an order of this court in the matter.").petition_type == "other_petition"


def test_initials_joined_to_a_name_are_masked_as_a_whole():
    for text, name in (("Mr.A.Ramesh,", "A.Ramesh"), ("Thiru.K.S.Kumar,", "K.S.Kumar"), ("Mr.P.Anand (age 40)", "P.Anand")):
        found = find_people(text)
        assert found and text[found[0].start:found[0].end] == name, text


def test_a_tamil_petition_is_recognised_from_its_own_words():
    from app.petition.builder.identify import identify
    cases = {"காசோலை மோசடி வழக்கு: காசோலை திரும்பி வந்தது": "cheque_dishonour", "பாகப்பிரிவினை கோரி வழக்கு. பாகப் பிரிவினை செய்ய": "partition",
             "நிரந்தர தடை உத்தரவு வேண்டி. தடை உத்தரவு கோருகிறேன்": "injunction"}
    for body, expected in cases.items():
        assert identify("மனு", "நீதிமன்றம்", body).petition_type == expected, body


def test_a_word_file_typed_in_an_old_tamil_font_is_converted_to_unicode():
    """Bamini-style text ('rd;ikg;gb' ...) is Tamil typed with an English keyboard; the builder must read it as Tamil."""
    import io

    from docx import Document

    from app.petition.builder.extract import extract

    legacy = ["khtl;l ePjpkd;wk;", "kD ghpR Kjw;bghUs;", "vjph;kDjhuh; kdpjhuiu mbj;J tpl;lhh; vd;gjhy; tho;f;ifiaj; bjhlu ,ayhJ",
              "nrYj;jg;gl;l topg;gof;F mjpf rl;lk; nghypYk; eilKiw nra;ag;gl;Ls;sJ", "kD jhf;fy; nra;tjw;F ,e;j ePjpkd;wj;jpw;F mjpfhuk; cs;sJ"] * 4
    buffer = io.BytesIO()
    document = Document()
    for line in legacy:
        document.add_paragraph(line)
    document.save(buffer)
    result = extract(buffer.getvalue())
    tamil_letters = sum("\u0b80" <= c <= "\u0bff" for p in result.paras for c in p.text)
    assert tamil_letters > 100, "the legacy text was not converted"
    assert any("old Tamil font" in w for w in result.warnings)


def test_plain_english_and_unicode_tamil_files_are_left_exactly_as_they_are():
    import io

    from docx import Document

    from app.petition.builder.extract import extract

    lines = ["The petitioner submits that this Hon'ble Court has jurisdiction to entertain this petition under the Act." * 2] * 3 + \
            ["மனுதாரர் தெரிவிப்பது, இந்த நீதிமன்றத்திற்கு இந்த மனுவை விசாரிக்க அதிகாரம் உள்ளது என்று தெரிவித்துக் கொள்கிறேன்."] * 3
    buffer = io.BytesIO()
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(buffer)
    result = extract(buffer.getvalue())
    assert [p.text for p in result.paras] == lines and not any("old Tamil font" in w for w in result.warnings)


def test_a_surname_both_spouses_carry_is_masked_everywhere():
    outcome = build([("IN THE COURT OF THE SUB JUDGE, SALEM", True), ("H.M.O.P. No. / 2025", True),
                     ("Thiru Rajan Pillai, S/o. Velan,", False), ("---- Petitioner", False), ("-Vs-", False),
                     ("Tmt Kala Pillai, W/o. Rajan,", False), ("---- Respondent", False),
                     ("PETITION UNDER SECTION 13(1)(ia) OF THE HINDU MARRIAGE ACT", True),
                     ("1. This Hon'ble Court has jurisdiction to entertain this petition.", False),
                     ("It is prayed that the marriage between the petitioner and the respondent be dissolved.", False),
                     ("I, Rajan Pillai, verify that the above is true.", False)])
    text = "\n".join(s["cleaned_template_text"] for s in outcome.document["document_structure"])
    assert "Pillai" not in text and "Rajan" not in text and "Kala" not in text


def test_a_tamil_name_is_found_again_with_a_case_ending():
    from app.petition.builder.facts import _tamil_stem

    assert _tamil_stem("கார்த்திக்கிற்கு") == "கார்த்திக்க" or _tamil_stem("கார்த்திக்கிற்கு").startswith("கார்த்திக்")
    assert _tamil_stem("பாலமுருகனுடன்") == "பாலமுருகன" or _tamil_stem("பாலமுருகனுடன்").startswith("பாலமுருக")
    assert _tamil_stem("மணி") == "மணி"  # too short to cut


def test_an_address_written_inside_a_sentence_is_masked_with_its_locality_words():
    from app.petition.builder.counsel import inline_address_facts

    text = "The petitioner and the respondent resided at No. 515, Main Road, Anbu Nagar, Melur, Chennai - 600 001 and later left."
    found = inline_address_facts(text)
    assert found and text[found[0].start:found[0].end] == "No. 515, Main Road, Anbu Nagar, Melur, Chennai - 600 001"
    assert inline_address_facts("Section 13(1) of the Act and No. 5 of 2020 apply.") == []


def test_the_court_city_is_masked_even_when_the_court_line_is_not_a_heading():
    outcome = build([("IN THE COURT OF THE JUDICIAL MAGISTRATE NO-1 AT SALEM", False), ("Crl.M.P.No. / 2025", False),
                     ("1. The petitioner will not abscond and undertake to appear when and where the court order to do so.", False),
                     ("Therefore, it is prayed that the court may be pleased to enlarge the petitioner on bail.", False)])
    text = "\n".join(s["cleaned_template_text"] for s in outcome.document["document_structure"])
    assert "SALEM" not in text


def test_a_title_in_title_case_and_a_prayer_that_says_pray_are_found():
    outcome = build([("IN THE COURT OF THE PRINCIPAL SUB JUDGE, SALEM", True), ("O.S.No. / 2025", True),
                     ("Mr.Ravi Kumar, S/o. Selvam ---- Plaintiff", False), ("-Vs-", False), ("Mr.Mani Raj, S/o. Pandi ---- Defendant", False),
                     ("Plaint For Recovery Of Money", True),
                     ("1. This Hon'ble Court has jurisdiction to try this suit as the cause of action arose within its limits.", False),
                     ("The plaintiff therefore prays that this Hon'ble Court may be pleased to pass a decree for the amount.", False)])
    ids = [s["section_id"] for s in outcome.document["document_structure"]]
    assert "petition_title" in ids and any(i.startswith("prayer") for i in ids)


def test_a_labelled_address_field_and_a_district_or_taluk_name_are_masked():
    from app.petition.builder.counsel import district_taluk_facts, labelled_address_facts

    row = "Full address | : 4/5, Gandhi street, Anbu Post, Salem"
    found = labelled_address_facts(row)
    assert found and row[found[0].start:found[0].end] == "4/5, Gandhi street, Anbu Post, Salem"
    text = "The Judge II at Greenfield District and the Lakeview Taluk and the Principal District Court"
    names = [text[f.start:f.end] for f in district_taluk_facts(text)]
    assert names == ["Greenfield", "Lakeview"]


def test_post_is_an_address_word_only_as_a_place_and_post_not_in_ordinary_sentences():
    from app.petition.builder.counsel import is_postal_line

    assert is_postal_line("Oakpet Post,")
    assert not is_postal_line("The parties lived together post the marriage for some time.")
    assert not is_postal_line("INDIA POST ACKNOWLEDGEMENT RECEIPT")
