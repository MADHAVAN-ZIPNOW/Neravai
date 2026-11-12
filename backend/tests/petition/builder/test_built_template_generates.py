"""A template made by the builder must produce a real petition through the same renderer and DOCX builder as the
hand-made one: every placeholder filled, nothing left over, standard wording kept, the lawyer's facts in the grounds."""
from datetime import date

import pytest

from app.petition.builder.pipeline import build_template
from app.petition.db.template_definition_repository import FieldDef, RuleDef, SectionDef, TemplateDefinition
from app.petition.services.template_renderer import Paragraph, render
from tests.petition.builder.sample_petitions import english_document


def definition_from(document: dict) -> TemplateDefinition:
    sections = [SectionDef(s["section_id"], s["section_name"], s["section_order"], s["section_type"], s["cleaned_template_text"],
                           s["condition"]["condition_key"], s["condition"]["condition_value"]) for s in document["document_structure"]]
    fields = [FieldDef(f["field_key"], f["field_label"], "json_array" if f["field_type"] == "array" else f["field_type"],
                       f["is_required"], f["validation_rule"] or "", f["depends_on"]["field_key"], f["depends_on"]["value"],
                       f["sensitive"]) for f in document["template_fields"]]
    ai = frozenset(r["section_id"] for r in document["ai_generated_sections"])
    return TemplateDefinition(1, document["template_metadata"]["template_name"], "1.0", "draft", "Tamil Nadu, India - Sub Court",
                              "English", None, sections, fields, [], ai)


SAMPLE = {"court_city": "Chennai", "petitioner_name": "Anitha Raj", "respondent_name": "Vijay Raj", "petitioner_age": 31,
          "respondent_age": 35, "petitioner_address": "7 Lake View Road, Chennai", "respondent_address": "9 Hill Street, Chennai",
          "petitioner_parentage_short": "W/o. Vijay Raj", "respondent_parentage_short": "S/o. Mohan Raj",
          "marriage_date": "2014-05-20", "separation_date": "2020-01-10", "signing_date": date.today().isoformat(),
          "signing_place": "Chennai", "court_fee_amount": 500, "advocate_name": "R. Meena", "advocate_enrolment_number": "Ms/99/2012",
          "counsel_firm_name": "Meena Associates", "counsel_firm_address": "2 Court Road, Chennai",
          "grounds_facts_input": "The respondent shouted at the petitioner on 05.03.2018.\nHe left the home on 10.01.2020.",
          "documents": [{"serial_number": 1, "document_date": "2014-05-20", "document_name": "Marriage certificate",
                         "document_type": "original"}]}


def test_a_built_template_makes_a_complete_petition_with_the_lawyers_own_facts():
    out = build_template(english_document(), "1", None, lambda t, l: [], set(), lambda *a: None)
    definition = definition_from(out.document)
    values = {f.key: SAMPLE.get(f.key, "Example") for f in definition.fields if f.type != "ai_generated"}
    values.update({k: v for k, v in SAMPLE.items() if k in {f.key for f in definition.fields}})
    result = render(definition, {"facts": {}, "fields": values}, date.today())
    text = "\n".join(b.text for b in result.blocks if isinstance(b, Paragraph))
    assert "{{" not in text and "Anitha Raj" in text and "Chennai" in text
    assert "has not filed any other petition" in text and "Hon'ble Court has jurisdiction" in text  # standard wording kept
    assert "2. The respondent shouted" in text and "3. He left the home" in text  # numbering continues after clause 1
    assert "Revathi" not in text and "Madurai" not in text  # nothing from the uploaded petition
    assert result.pending_sections == []
