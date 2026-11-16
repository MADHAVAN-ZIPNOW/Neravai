"""Lawyers differ in every petition, so the petitioner's counsel and the respondent's counsel are never template wording:
their names, Bar Council numbers and firm addresses become placeholders. Made-up names only."""
from app.petition.builder.assemble import assemble
from app.petition.builder.facts import collect
from app.petition.builder.model import Para, Segment
from app.petition.builder.registry import Registry

PETITIONER_BLOCK = ["மனுதாரர் தரப்பு வழக்கறிஞர்கள்", "M/s.", "A.KUMARAN,M.B.A.,LL.B(HONS).,(M/S.101/2001).,",
                    "R.MEENA,B.Sc.,LL.B.,(M/S.202/2010).,", "Advocates, No.9, Lake View Road, Salem,"]
RESPONDENT_BLOCK = ["Counsel for the Respondent:-", "M/s.", "S.RAVINDRAN,B.A.,B.L.,(Ms/303/2005).,", "Advocates, 5 Fort Street, Madurai."]


def template_of(lines: list[str]) -> tuple[str, Registry]:
    registry = Registry()
    segment = Segment("counsel_backing_page", "counsel", [Para(line) for line in lines])
    hits = collect([segment], registry)
    sections, _flags, _separate = assemble([segment], hits, registry, None)
    return next(s.text for s in sections if s.section_id == "counsel_backing_page"), registry


def test_every_petitioner_advocate_becomes_one_placeholder_and_no_name_is_left():
    text, registry = template_of(PETITIONER_BLOCK)
    for leaked in ("KUMARAN", "MEENA", "101/2001", "202/2010", "Lake View", "Salem"):
        assert leaked not in text, leaked
    assert text.count("{{advocate_name}}") == 1  # two advocates, one line
    assert {"advocate_name", "advocate_enrolment_number", "counsel_firm_address"} <= set(registry.specs)
    assert "person_name_1" not in registry.specs  # the second advocate is not given a numbered name


def test_cover_page_copies_without_enrolment_numbers_are_masked_too():
    """The same advocate list is repeated on cover pages as bare 'NAME, degrees,' lines."""
    lines = ["Counsel for the Petitioner:-", "M/s.", "A.KUMARAN,M.B.A.,LL.B(HONS).,", "R.MEENA, B.Sc., LL.B.,",
             "Advocates, No.9, Lake View Road, Salem,"]
    text, registry = template_of(lines)
    for leaked in ("KUMARAN", "MEENA", "LL.B", "Lake View", "Salem"):
        assert leaked not in text, leaked
    assert text.count("{{advocate_name}}") == 1 and "Counsel for the Petitioner" in text


def test_ordinary_sentences_with_a_degree_word_are_not_mistaken_for_a_lawyer():
    text, registry = template_of(["The petitioner holds a B.A. degree and works as a teacher in a school."])
    assert "advocate_name" not in registry.specs


def test_the_respondents_lawyer_has_separate_placeholders():
    text, registry = template_of(RESPONDENT_BLOCK)
    for leaked in ("RAVINDRAN", "303/2005", "Fort Street", "Madurai"):
        assert leaked not in text, leaked
    assert {"respondent_advocate_name", "respondent_advocate_enrolment_number", "respondent_advocate_address"} <= set(registry.specs)
    assert "advocate_name" not in registry.specs  # nothing is filed under the petitioner's side


def test_both_sides_in_one_page_keep_their_own_variables():
    text, registry = template_of(PETITIONER_BLOCK + RESPONDENT_BLOCK)
    assert "{{advocate_name}}" in text and "{{respondent_advocate_name}}" in text
    assert registry.values["advocate_name"] != registry.values["respondent_advocate_name"]


def test_the_words_around_the_lawyers_stay_as_template_wording():
    text, _registry = template_of(PETITIONER_BLOCK)
    assert "மனுதாரர் தரப்பு வழக்கறிஞர்கள்" in text and "Advocates," in text
