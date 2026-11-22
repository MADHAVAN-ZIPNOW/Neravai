"""Claude creates the petition from the stored template; code checks it before the Word file is built (FAKE Claude, invented text)."""
from types import SimpleNamespace

from app.petition.db.template_definition_repository import SectionDef, TemplateDefinition
from app.petition.services.petition_composer import compose
from app.petition.services.template_renderer import Paragraph, Table

SECTIONS = [SectionDef("parties", "Parties", 1, "variable_text", "{{petitioner_name}} ... Petitioner", None, None),
            SectionDef("prayer", "Prayer", 2, "fixed_legal_text", "It is therefore prayed that this Hon'ble Court may dissolve the marriage.", None, None),
            SectionDef("documents", "Documents", 3, "variable_text", "{{documents}}", None, None)]
DEFINITION = TemplateDefinition(1, "t", "1.0", "approved", "Tamil Nadu", "English", None, SECTIONS, [], [], frozenset())
BLOCKS = [Paragraph("Meena ... Petitioner", section="parties"), Paragraph("Married on 10.06.2016.", section="parties"),
          Paragraph("It is therefore prayed that this Hon'ble Court may dissolve the marriage.", section="prayer"),
          Table([["No", "Document"], ["1", "Invitation"]])]
VALUES = {"petitioner_name": "Meena", "marriage_date": "2016-06-10"}


def fake(sections, notes=()):
    async def run(prompt, options):
        return [SimpleNamespace(is_error=False, api_error_status=None, structured_output={"sections": sections, "notes": list(notes)},
                                result="", stop_reason="end_turn", subtype="success")]
    return run


def test_claudes_petition_is_used_with_the_template_layout_and_table():
    run = fake([{"section_id": "parties", "paragraphs": ["Meena ... Petitioner", "The parties married on 10.06.2016."]},
                {"section_id": "prayer", "paragraphs": ["It is therefore prayed that this Hon'ble Court may be pleased to dissolve the marriage."]}],
               notes=["Confirm the court."])
    blocks, notes = compose(DEFINITION, VALUES, BLOCKS, run_query=run)
    assert [b.text for b in blocks if isinstance(b, Paragraph)][1] == "The parties married on 10.06.2016."
    assert any(isinstance(b, Table) for b in blocks) and notes == ["Confirm the court."]
    assert all(b.section in ("parties", "prayer") for b in blocks if isinstance(b, Paragraph))


def test_a_section_with_an_invented_number_or_rewritten_legal_wording_keeps_the_filled_in_text():
    run = fake([{"section_id": "parties", "paragraphs": ["Meena ... Petitioner", "Married on 10.06.2016 at Door No. 77."]},
                {"section_id": "prayer", "paragraphs": ["Kindly grant whatever relief seems fit."]}])
    blocks, _ = compose(DEFINITION, VALUES, BLOCKS, run_query=run)
    texts = [b.text for b in blocks if isinstance(b, Paragraph)]
    assert texts == [b.text for b in BLOCKS if isinstance(b, Paragraph)]


def test_a_petition_that_loses_a_party_name_or_date_is_not_used():
    run = fake([{"section_id": "parties", "paragraphs": ["The petitioner ... Petitioner", "They married."]},
                {"section_id": "prayer", "paragraphs": ["It is therefore prayed that this Hon'ble Court may dissolve the marriage."]}])
    assert compose(DEFINITION, VALUES, BLOCKS, run_query=run) is None


def test_paragraph_numbering_is_not_an_invented_number():
    run = fake([{"section_id": "parties", "paragraphs": ["Meena ... Petitioner", "7. Married on 10.06.2016."]},
                {"section_id": "prayer", "paragraphs": ["It is therefore prayed that this Hon'ble Court may dissolve the marriage."]}])
    blocks, _ = compose(DEFINITION, VALUES, BLOCKS, run_query=run)
    assert "7. Married on 10.06.2016." in [b.text for b in blocks if isinstance(b, Paragraph)]
