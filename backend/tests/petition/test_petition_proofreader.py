"""Claude proofreads the generated petition before download; code guards what it may change (FAKE Claude, invented text)."""
from types import SimpleNamespace

from app.petition.services.petition_proofreader import proofread
from app.petition.services.template_renderer import Paragraph, Table

BLOCKS = [Paragraph("IN THE FAMILY COURT AT CHENNAI"), Paragraph("1. The petitioners both submits that they married on 10.06.2016."),
          Paragraph("2. The parents gave TEST-VALUE as dowry."), Table([["1", "Invitation"]]), Paragraph("Advocate"), Paragraph("Advocate")]
VALUES = {"petitioner_name": "Meena", "marriage_date": "2016-06-10", "has_dowry_details": False}


def fake(answer):
    seen = []

    async def run(prompt, options):
        seen.append(prompt)
        return [SimpleNamespace(is_error=False, api_error_status=None, structured_output=answer, result="", stop_reason="end_turn",
                                subtype="success")]
    return run, seen


def test_corrections_are_applied_paragraph_by_paragraph_and_the_layout_kept():
    run, seen = fake({"edits": [{"index": 1, "text": "1. The petitioner submits that the parties married on 10.06.2016."}],
                      "remove": [2, 5], "notes": ["Check the court name."]})
    out, notes = proofread(BLOCKS, VALUES, run_query=run)
    texts = [b.text for b in out if isinstance(b, Paragraph)]
    assert texts == ["IN THE FAMILY COURT AT CHENNAI", "1. The petitioner submits that the parties married on 10.06.2016.", "Advocate"]
    assert any(isinstance(b, Table) for b in out) and notes == ["Check the court name."]
    assert "[2] 2. The parents gave TEST-VALUE" in seen[0] and "has_dowry_details: False" in seen[0]


def test_an_edit_that_invents_a_number_or_rewrites_too_much_is_dropped():
    run, _ = fake({"edits": [{"index": 1, "text": "1. They married on 12.07.2015 at Madurai."},
                             {"index": 0, "text": "IN THE FAMILY COURT AT CHENNAI " + "with a much longer heading " * 10}],
                   "remove": [], "notes": []})
    out, _ = proofread(BLOCKS, VALUES, run_query=run)
    assert out[1].text == BLOCKS[1].text and out[0].text == BLOCKS[0].text


def test_too_many_removals_are_refused():
    run, _ = fake({"edits": [], "remove": [0, 1, 2, 4], "notes": []})
    out, _ = proofread(BLOCKS, VALUES, run_query=run)
    assert len(out) == len(BLOCKS)
