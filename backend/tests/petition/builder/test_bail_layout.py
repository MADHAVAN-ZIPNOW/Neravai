"""A criminal (bail) petition lays itself out differently from a divorce petition: the parties have no title or relation
word ('Name (age 33),' then the address, then '---- Petitioner / Accused'), the title is 'BAIL PETITION FILED U/S 437', the
police station is a party line, and the cover page is repeated after the prayer. Made-up people and places only."""
from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.names import named_with_age, police_station_facts
from app.petition.builder.pipeline import build_template

COURT = "IN THE COURT OF THE DISTRICT MUNSIF CUM JUDICIAL MAGISTRATE, SALEM"
PARTIES = ["Arjun Velan (age 41),", "S/o.Murugan,", "No. 7/22, Lake street, Pudur,", "Karur Post, Mettur Taluk,",
           "Erode District ---- Petitioner / Accused", "-Vs-", "S.H.O.,", "Mettur Township PS,",
           "Cr.No.45 / 2025 ---- Respondent / Complainant"]
TITLE = "BAIL PETITION FILED U/S 437 Cr.P.C"
BODY = ["The petitioner respectfully submitted that the above said petitioner is accused in this case.",
        "The petitioner is respectable law-abiding citizen and having permanent place of residence.",
        "The petitioner will not abscond and undertake to appear when and where the court order to do so.",
        "No prior application was filed before this court / High court.",
        "Therefore, it is prayed that the court may be pleased to enlarge the petitioner on bail in the interest of justice.",
        "Date: 12.03.2025.", "Place: Salem. Advocate"]
COVER = ["Counsel for Petitioner / Accused", "K.V", "P.Selvam,B.A.,LL.B.,", "T.Kumar,B.Sc.,LL.B.,", "Cell.No : 9876501234,9876501235."]
LEAKS = ["Arjun", "Velan", "Murugan", "Lake street", "Pudur", "Karur", "Mettur", "Erode", "Selvam", "Kumar", "K.V", "9876501234",
         "Cell.No", "7/22", "Salem", "45 / 2025"]


def bail_petition() -> ExtractedDocument:
    paras = [Para(COURT, 1, True), Para("Crl.M.P.No. / 2025", 1, True)] + [Para(t) for t in PARTIES] + [Para(TITLE, 1, True)]
    paras += [Para(t) for t in BODY]
    paras += [Para(COURT, 2, True), Para("Crl.M.P.No. / 2025", 2, True)] + [Para(t, 2) for t in PARTIES[:6]]
    paras += [Para(t, 2) for t in PARTIES[6:8]] + [Para(PARTIES[8].replace("Cr.No.45 / 2025 ", ""), 2), Para(TITLE, 2, True)]
    paras += [Para(t, 2, t.startswith(("K.", "P.", "T.", "Cell"))) for t in COVER]
    return ExtractedDocument(paras, 2, "docx")


def build():
    return build_template(bail_petition(), "t", None, lambda kind, language: [], set(), lambda *args: None)


def texts(outcome) -> dict[str, str]:
    return {s["section_id"]: s["cleaned_template_text"] for s in outcome.document["document_structure"]}


def test_nothing_of_the_client_the_police_or_the_lawyers_is_left():
    outcome = build()
    everything = "\n".join(texts(outcome).values())
    assert [w for w in LEAKS if w in everything] == []


def test_the_title_is_its_own_section_and_the_cover_page_is_not_inside_the_prayer():
    sections = texts(build())
    assert "petition_title" in sections and "U/S 437" in sections["petition_title"]
    assert "counsel_backing_page" in sections and "Counsel for Petitioner" in sections["counsel_backing_page"]
    assert "IN THE COURT" not in sections["prayer"] and "prayed" in sections["prayer"]


def test_the_party_lines_become_the_parties_variables_and_the_police_station_is_one_too():
    outcome = build()
    fields = {f["field_key"] for f in outcome.document["template_fields"]}
    assert {"petitioner_name", "petitioner_address", "police_station", "fir_number", "advocate_name"} <= fields
    assert "S.H.O.," in texts(outcome)["party_block"]  # the officer's designation is standard wording, not a name


def test_standard_bail_wording_is_kept_and_the_build_is_not_blocked():
    outcome = build()
    assert "will not abscond" in "\n".join(texts(outcome).values())
    assert outcome.report["recommendation"] == "ready_for_review"
    assert [c for c in outcome.report["checks"] if c["status"] == "fail"] == []


def test_a_name_with_an_age_in_brackets_and_a_police_station_are_found():
    assert [("Rajan Kumar", "person_name")] == [("Rajan Kumar", f.kind) for f in named_with_age("Rajan Kumar (age 30),")]
    english = police_station_facts("Hillpur Township PS,")
    assert english and "Hillpur Township PS,"[english[0].start:english[0].end] == "Hillpur Township"
    tamil = police_station_facts("சேலம் காவல் நிலையம்")
    assert tamil and "சேலம் காவல் நிலையம்"[tamil[0].start:tamil[0].end] == "சேலம்"


def test_a_name_that_is_still_in_the_template_blocks_the_build():
    from app.petition.builder.model import RemovedFact, TemplateSegment
    from app.petition.builder.registry import Registry
    from app.petition.builder.verify import check_no_facts_left

    registry = Registry()
    registry.facts.append(RemovedFact("Arjun Velan", "person_name", "petitioner_name", 1, 0.8, "party_block"))
    leaked = TemplateSegment("clause_1", "Clause", "fixed_legal_text", "The said Velan was arrested.", "", [])
    assert check_no_facts_left([leaked], registry).status == "fail"


def test_a_repeated_cover_page_reuses_the_partys_variables_instead_of_numbered_ones():
    fields = {f["field_key"] for f in build().document["template_fields"]}
    assert "age_1" not in fields and "petitioner_age" in fields
