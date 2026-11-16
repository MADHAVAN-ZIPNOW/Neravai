"""Addresses written one piece per line (door number, street, village, post, taluk, district, pincode) must not stay in a
template, whoever they belong to. Made-up places only."""
from app.petition.builder.assemble import assemble
from app.petition.builder.detect import find_structured
from app.petition.builder.facts import collect
from app.petition.builder.model import Para, Segment
from app.petition.builder.registry import Registry


def template_of(lines: list[str], kind: str = "counsel") -> tuple[str, Registry]:
    registry = Registry()
    segment = Segment("counsel_backing_page", kind, [Para(line) for line in lines])
    hits = collect([segment], registry)
    sections, _flags, _separate = assemble([segment], hits, registry, None)
    return next(s.text for s in sections if s.section_id == "counsel_backing_page"), registry


def test_a_pincode_that_ends_a_sentence_is_found_but_a_decimal_is_not():
    assert any(f.kind == "pincode" for f in find_structured("Salem District - 636001."))
    assert not any(f.kind == "pincode" for f in find_structured("The cost was 636001.5 units"))


def test_a_petitioners_multi_line_address_becomes_one_placeholder():
    text, registry = template_of(["Thiru A. Mohan, S/o. Raman,", "Door No. 12, North Street,", "Anbu Nagar, Melur,", "Sathy Post,",
                                  "Pollachi Taluk,", "Coimbatore District-641001. --- Petitioner"])
    for leaked in ("North Street", "Anbu Nagar", "Melur", "Sathy", "Pollachi", "Coimbatore", "641001"):
        assert leaked not in text, leaked
    assert text.count("{{petitioner_address}}") == 2  # the five lines collapse; the last keeps its '--- Petitioner' label
    assert "--- Petitioner" in text and "petitioner_address" in registry.specs


def test_a_tamil_respondents_address_with_a_village_line_that_has_no_cue():
    text, registry = template_of(["கதவு எண். 12, வடக்கு தெரு,", "கு.நல்லூர், குப்பநத்தம்,", "வி.சாத்தமங்கலம் அஞ்சல்,", "கிழக்கு வட்டம்,",
                                  "சேலம் மாவட்டம்-636001. ---எதிர்மனுதாரர்"])
    for leaked in ("நல்லூர்", "குப்பநத்தம்", "சாத்தமங்கலம்", "சேலம்", "636001"):
        assert leaked not in text, leaked
    assert "respondent_address" in registry.specs and "---எதிர்மனுதாரர்" in text


def test_the_lawyers_firm_address_continues_over_several_lines_and_the_phone_label_goes():
    text, registry = template_of(["Advocates, No.9, Lake View Road, Salem,", "Omalur Taluk, Salem District – 636001.",
                                  "Cell No:- 9876543210."])
    for leaked in ("Lake View", "Omalur", "Salem", "636001", "9876543210", "Cell No"):
        assert leaked not in text, leaked
    assert "{{counsel_firm_address}}" in text and "Advocates," in text


def test_ordinary_court_sentences_are_not_mistaken_for_addresses():
    lines = ["The Hon'ble District Court has jurisdiction.", "This Hon'ble Court is the proper court under the Act."]
    text, _registry = template_of(lines)
    assert "{{" not in text
