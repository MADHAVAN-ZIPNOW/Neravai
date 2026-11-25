"""End-to-end tests of the builder engine on made-up petitions (English and Tamil): no original fact may survive in the
template, the template must pass the same rules as an uploaded one, and the Tamil result must match the divorce
template the firm wrote by hand. No database, no model."""
import io
import json
from pathlib import Path

import pytest

from app.petition.builder import verify
from app.petition.builder.extract import extract
from app.petition.builder.llm import ClauseAsker
from app.petition.builder.model import TemplateSegment
from app.petition.builder.pipeline import build_template
from app.petition.builder.registry import Registry
from app.petition.builder.textutil import PLACEHOLDER
from app.petition.schemas.template_schema import TemplateDocument
from app.petition.services.petition_llm_client import PetitionLlmUnavailable
from app.petition.services.template_validation import run_checks
from tests.petition.builder.sample_petitions import (FACTS_IN_ENGLISH, TAMIL_SECRETS, english_document, tamil_document)

V12 = json.loads((Path(__file__).parents[1] / "fixtures" / "divorce-template-v1.2.json").read_text(encoding="utf-8"))
V12_FIELDS = {f["field_key"] for f in V12["template_fields"]}


def build(doc, ask=None, candidates=None):
    events = []
    out = build_template(doc, "1", ask, candidates or (lambda t, l: []), set(), lambda *a: events.append(a))
    return out, events


def template_text(out) -> str:
    return " ".join(s["cleaned_template_text"] for s in out.document["document_structure"])


def test_english_petition_loses_every_fact_and_passes_the_upload_rules():
    out, events = build(english_document())
    text = template_text(out)
    assert [f for f in FACTS_IN_ENGLISH if f.lower() in text.lower()] == []
    assert out.report["recommendation"] == "ready_for_review"
    parsed = TemplateDocument.model_validate(out.document)
    assert [c for c in run_checks(parsed) if c.status == "fail"] == []
    assert out.document["template_metadata"]["status"] == "draft"  # a build is never approved
    assert [e[0] for e in events if e[1] == "done"] == ["segment", "find_facts", "build_template", "verify", "compare"]


def test_english_template_keeps_the_standard_wording_and_one_grounds_section():
    out, _ = build(english_document())
    text = template_text(out)
    for kept in ("has not filed any other petition", "Hon'ble Court has jurisdiction", "decree of divorce", "SECTION 13(1)(ia)"):
        assert kept in text
    for gone in ("beat the Petitioner", "drove her out", "Aadhira"):
        assert gone not in text
    sections = {s["section_id"]: s for s in out.document["document_structure"]}
    assert sections["grounds_section"]["section_type"] == "ai_generated_section"
    assert out.document["ai_generated_sections"][0]["required_inputs"] == ["grounds_facts_input"]
    assert "{{documents}}" in sections["documents_list"]["cleaned_template_text"]


def test_the_court_heading_is_never_hard_coded():
    out, _ = build(english_document())
    heading = out.document["document_structure"][0]
    assert heading["section_id"] == "court_heading" and "MADURAI" not in heading["cleaned_template_text"]
    assert "{{court_city}}" in heading["cleaned_template_text"]


def test_tamil_petition_matches_the_hand_made_divorce_template():
    out, _ = build(tamil_document())
    text = template_text(out)
    assert [s for s in TAMIL_SECRETS if s in text] == []
    assert out.report["recommendation"] == "ready_for_review"
    made = {f["field_key"] for f in out.document["template_fields"]}
    shared = made & V12_FIELDS
    # the builder reuses the v1.2 names, so the assistant's chat already knows them
    assert {"court_city", "petitioner_name", "respondent_name", "petitioner_address", "respondent_address", "petitioner_age",
            "marriage_date", "marriage_place", "separation_date", "court_fee_amount", "signing_date", "signing_place",
            "advocate_name", "advocate_enrolment_number", "petitioner_parentage_long", "respondent_parentage_short",
            "grounds_facts_input", "grounds_section", "documents"} <= shared
    ids = [s["section_id"] for s in out.document["document_structure"]]
    for expected in ("court_heading", "party_block", "petition_title", "petitioner_details", "respondent_details", "prayer",
                     "verification", "documents_list", "address_list", "counsel_backing_page"):
        assert expected in ids
    assert out.identity.petition_type == "divorce_contested_cruelty" and out.identity.language == "tamil"


def test_the_same_person_is_one_variable_everywhere():
    out, _ = build(english_document())
    names = [f for f in out.report["removed_facts"] if f["variable"] == "petitioner_name"]
    assert len({f["section"] for f in names}) >= 1 and out.document["template_fields"]
    assert sum(1 for f in out.document["template_fields"] if f["field_key"] == "petitioner_name") == 1


def test_the_report_never_holds_a_removed_fact():
    out, _ = build(english_document())
    blob = json.dumps(out.report, ensure_ascii=False) + json.dumps(out.document, ensure_ascii=False)
    assert "Revathi" not in blob and "Gandhi" not in blob and "15.01.2015" not in blob
    assert all(len(f["preview"]) < 20 for f in out.report["removed_facts"])


def test_a_second_identical_upload_is_flagged_as_a_duplicate():
    first, _ = build(english_document())
    parsed = first.document["document_structure"]
    stored = [__import__("app.petition.builder.match", fromlist=["Candidate"]).Candidate(
        5, "tn_x", "1.0", None, [(s["section_id"], s["cleaned_template_text"]) for s in parsed])]
    again, _ = build(english_document(), candidates=lambda t, l: stored)
    assert again.report["match"]["decision"] == "duplicate" and again.report["recommendation"] == "blocked"


def test_the_model_is_only_a_tie_breaker_and_its_absence_is_safe():
    class Down:
        def status(self):
            return {"model_ready": False}

        def ask_json(self, *a, **k):
            raise PetitionLlmUnavailable("down")

    asker = ClauseAsker(Down())  # type: ignore[arg-type]
    assert asker("anything") is None and asker.unavailable
    assert ClauseAsker(None)("anything") is None
    out, _ = build(english_document(), ask=asker)
    assert out.report["recommendation"] == "ready_for_review"


# the safety net --------------------------------------------------------------------------------------------------------
def test_the_sweep_removes_a_fact_the_first_passes_missed_and_the_checks_catch_the_rest():
    registry = Registry()
    seg = TemplateSegment("clause_1", "Clause", "fixed_legal_text", "Paid on 12.08.2019 by Ramesh at 9876543210.", "", [])
    assert verify.check_no_patterns([seg]).status == "fail"
    assert verify.sweep([seg], registry) >= 2
    assert "12.08.2019" not in seg.text and "9876543210" not in seg.text and verify.check_no_patterns([seg]).status == "pass"
    registry.values["petitioner_name"] = ["Ramesh"]
    seg2 = TemplateSegment("clause_2", "Clause", "fixed_legal_text", "Ramesh paid.", "", [])
    registry.record(__import__("app.petition.builder.detect", fromlist=["Found"]).Found(0, 6, "person_name"), "Ramesh",
                    "petitioner_name", 1, "x")
    assert verify.check_no_facts_left([seg2], registry).status == "fail"
    verify.sweep([seg2], registry)
    assert seg2.text.startswith("{{petitioner_name}}")


def test_words_run_together_block_the_build():
    assert verify.check_reading(["normal words here"] * 10).status == "pass"
    assert verify.check_reading(["x" * 60] + ["fine text"] * 5).status == "fail"


def test_every_placeholder_has_a_sample_value():
    out, _ = build(english_document())
    keys = {f["field_key"] for f in out.document["template_fields"]}
    used = set(PLACEHOLDER.findall(template_text(out)))
    assert used <= keys


# real files ------------------------------------------------------------------------------------------------------------
def make_docx() -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    document = Document()
    for text, centered in ((t, c) for t, c in __import__("tests.petition.builder.sample_petitions", fromlist=["x"]).ENGLISH_LINES
                           if " | " not in t):
        paragraph = document.add_paragraph(text)
        if centered:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_a_real_docx_file_is_read_and_built():
    pytest.importorskip("docx")
    doc = extract(make_docx())
    assert doc.method == "docx" and len(doc.paras) > 20
    out, _ = build(doc)
    assert [f for f in FACTS_IN_ENGLISH if f.lower() in template_text(out).lower()] == []


def test_a_real_pdf_file_is_read_and_built():
    pytest.importorskip("docx")
    pytest.importorskip("fitz")
    from docx.shared import Cm
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from app.petition.services.pdf_export import PdfError, docx_to_pdf

    document = Document()
    for section in document.sections:
        section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    for text, centered in __import__("tests.petition.builder.sample_petitions", fromlist=["x"]).ENGLISH_LINES:
        if " | " not in text:
            paragraph = document.add_paragraph(text)
            if centered:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    buffer = io.BytesIO()
    document.save(buffer)
    try:
        pdf = docx_to_pdf(buffer.getvalue())
    except (PdfError, OSError, FileNotFoundError):
        pytest.skip("LibreOffice is not available here")
    doc = extract(pdf)
    assert doc.method == "pdf_text"
    out, _ = build(doc)
    assert [f for f in FACTS_IN_ENGLISH if f.lower() in template_text(out).lower()] == []
