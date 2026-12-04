import dataclasses
import io
import stat
import sys
from datetime import date

from tests.petition.fakes import uid
import pytest

pytest.importorskip("docx")
from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

from app.petition.db.template_definition_repository import SectionDef  # noqa: E402
from app.petition.services import case_service  # noqa: E402
from app.petition.services.docx_builder import build_docx  # noqa: E402
from app.petition.services.generated_storage import GeneratedStorage  # noqa: E402
from app.petition.services.local_template_storage import LocalTemplateStorage  # noqa: E402
from app.petition.services.template_renderer import (InvalidCaseData, MissingRequiredFields, Paragraph, Table,  # noqa: E402
                                            UnresolvedPlaceholders, children_clause, render)
from tests.petition.assistant_helpers import FakeSession, complete_case_data, definition, docx_template, wire  # noqa: E402

TODAY = date(2026, 11, 10)
EXTRA = SectionDef("extra", "Extra", 99, "fixed_legal_text", "Hello {{ghost_value}}", None, None)


def run(data=None, **kwargs):
    return render(definition(**kwargs), data if data is not None else complete_case_data(), TODAY)


def text(result) -> str:
    return "\n".join(b.text if isinstance(b, Paragraph) else " | ".join(c for r in b.rows for c in r) for b in result.blocks)


# 16 placeholder replacement
def test_placeholders_are_replaced_with_case_values():
    out = text(run())
    for expected in ("Example City", "Meena", "Ravi", "15.03.2010", "01.06.2023", "Example Hall,", "50", "Example Advocate",
                     "Example Village"):
        assert expected in out
    assert "{{" not in out and "}}" not in out


def test_dates_are_written_day_month_year():
    out = text(run())
    assert "15.03.2010" in out and "2010-03-15" not in out


def test_case_number_and_year_are_blank_lines_until_the_court_assigns_them():
    assert "HMOP.NO. ________ / ________" in text(run())
    assert "HMOP.NO. 32 / 2026" in text(run(complete_case_data(case_number="32", case_year=2026)))


def test_the_grounds_are_the_lawyers_text_then_the_incidents_then_a_clear_pending_mark():
    from_incidents = run()
    out = text(from_incidents)
    assert "2. Example grounds facts." in out and "[GROUNDS_SECTION_PENDING]" not in out and from_incidents.pending_sections == []
    written = run(complete_case_data(grounds_section="Lawyer wrote this."))
    assert "Lawyer wrote this." in text(written) and "Example grounds facts." not in text(written)
    # only when there is neither a grounds text nor any incidents is a clear marker left
    optional = dataclasses.replace(definition(), fields=[dataclasses.replace(f, required=False) if f.key == "grounds_facts_input" else f
                                                         for f in definition().fields])
    data = complete_case_data()
    data["facts"]["grounds_facts_input"] = None
    gap = render(optional, data, TODAY)
    assert "[GROUNDS_SECTION_PENDING]" in text(gap) and gap.pending_sections == ["grounds_section"]


def test_incidents_become_numbered_paragraphs_without_being_rewritten():
    data = complete_case_data()
    data["facts"]["grounds_facts_input"] = "First incident.\nSecond incident."
    paragraphs = [b.text for b in render(definition(), data, TODAY).blocks if isinstance(b, Paragraph)]
    assert "2. First incident." in paragraphs and "3. Second incident." in paragraphs


def test_incidents_that_already_carry_numbers_are_kept_as_typed():
    data = complete_case_data()
    data["facts"]["grounds_facts_input"] = "3. First incident.\n4. Second incident."
    paragraphs = [b.text for b in render(definition(), data, TODAY).blocks if isinstance(b, Paragraph)]
    assert "3. First incident." in paragraphs and "4. Second incident." in paragraphs and "2. 3. First incident." not in paragraphs


def test_the_renderer_never_calls_a_model():
    assert "llm" not in sys.modules["app.petition.services.template_renderer"].__dict__


# 14 children conditional
def test_children_clause_appears_when_the_parent_is_true():
    out = text(run())
    assert "கடந்த 10.02.2011 Arun என்ற ஆண் குழந்தை பிறந்தது." in out


def test_children_clause_is_skipped_when_the_parent_is_false():
    result = run(complete_case_data(has_children=False))
    assert "குழந்தை பிறந்தது" not in text(result) and "children_clause" in result.skipped_sections


def test_each_child_gets_a_clause_and_gender_words_are_tamil():
    clause = children_clause([{"name": "Arun", "date_of_birth": "2011-02-10", "gender": "male"},
                              {"name": "Divya", "date_of_birth": "2014-05-20", "gender": "girl"}])
    assert clause == ("கடந்த 10.02.2011 Arun என்ற ஆண் குழந்தை பிறந்தது, "
                      "கடந்த 20.05.2014 Divya என்ற பெண் குழந்தை பிறந்தது")


# 15 dowry conditional
def test_dowry_sentence_joins_the_marriage_paragraph_when_the_parent_is_true():
    result = run(complete_case_data(has_dowry_details=True, dowry_details="8 sovereign gold"))
    paragraphs = [b.text for b in result.blocks if isinstance(b, Paragraph)]
    marriage = next(p for p in paragraphs if p.startswith("1. மனுதாரர் தெரிவிப்பது"))
    assert marriage.endswith("8 sovereign gold சீர்வரிசையாக கொடுத்தார்கள்.") and "திருமணம் நடைபெற்றது." in marriage


def test_dowry_sentence_is_skipped_when_the_parent_is_false():
    result = run(complete_case_data(has_dowry_details=False, dowry_details="ignored"))
    assert "சீர்வரிசையாக" not in text(result) and "ignored" not in text(result)


def test_dowry_details_are_required_when_the_parent_is_true():
    with pytest.raises(MissingRequiredFields) as caught:
        run(complete_case_data(has_dowry_details=True))
    assert caught.value.details == ["dowry_details"]


# sensitive allegations
def test_sensitive_section_needs_the_lawyers_approval():
    assert "sensitive_grounds_section" in run().skipped_sections
    data = complete_case_data(sensitive_allegations_approved=True, sensitive_allegations_input="Lawyer supplied fact.")
    result = run(data)
    # numbering continues after the grounds paragraph (2.), so the approved facts are 3. - not a second paragraph 2.
    assert "2. Example grounds facts." in text(result) and "3. Lawyer supplied fact." in text(result)
    assert result.pending_sections == []


# jurisdiction variants
@pytest.mark.parametrize("who,present,absent", [
    ("respondent_left", "மனுதாரரை விட்டு எதிர் மனுதாரர் பிரிந்து சென்ற 01.06.2023", "எதிர் மனுதாரரை விட்டு மனுதாரர்"),
    ("petitioner_left", "", "எதிர் மனுதாரரை விட்டு மனுதாரர்"),  # wording not approved yet: sentence left out
    ("both_left", "", "மனுதாரரும் எதிர் மனுதாரரும் பிரிந்து சென்ற"),  # wording not approved yet: sentence left out
])
def test_exactly_one_jurisdiction_variant_is_used(who, present, absent):
    out = text(run(complete_case_data(who_left_matrimonial_home=who)))
    assert present in out and absent not in out and "[" not in out.replace("[GROUNDS", "")


def test_the_jurisdiction_paragraph_is_one_paragraph():
    paragraphs = [b.text for b in run().blocks if isinstance(b, Paragraph)]
    joined = [p for p in paragraphs if "காலம் முதலும்" in p and "தாக்கல் செய்யப்படுகிறது" in p]
    assert len(joined) == 1 and "வழக்கு மூலம் உற்பத்தி." in joined[0]


# documents table
def test_documents_become_a_table_with_the_template_header():
    table = next(b for b in run().blocks if isinstance(b, Table))
    assert table.rows[0] == ["எண்", "தேதி", "ஆவணங்கள்", "விபரம்"]
    assert table.rows[1:] == [["1", "15.03.2010", "Wedding invitation", "அசல்"], ["2", "", "Family card", "நகல்"]]


def test_a_document_type_without_an_approved_tamil_label_is_refused():
    docs = [{"serial_number": 1, "document_date": None, "document_name": "Deed", "document_type": "certified_copy"}]
    with pytest.raises(InvalidCaseData) as caught:
        run(complete_case_data(documents=docs))
    assert "certified_copy" in caught.value.details[0]


# 12, 13 validation
def test_missing_required_fields_block_the_render():
    data = complete_case_data()
    del data["fields"]["court_city"]
    data["facts"]["petitioner"].pop("full_name")
    with pytest.raises(MissingRequiredFields) as caught:
        run(data)
    assert set(caught.value.details) == {"court_city", "petitioner_name"}


def test_dates_out_of_order_block_the_render():
    with pytest.raises(InvalidCaseData) as caught:
        run(complete_case_data(separation_date="2009-01-01"))
    assert "separation_date must be after marriage_date" in caught.value.details
    with pytest.raises(InvalidCaseData) as caught:
        run(complete_case_data(separation_date="2027-06-01", signing_date="2026-12-15"))
    assert "separation_date must not be after signing_date" in caught.value.details


# 17 unresolved placeholders block export
def test_an_unresolved_placeholder_blocks_the_render():
    with pytest.raises(UnresolvedPlaceholders) as caught:
        run(extra_sections=(EXTRA,))
    assert caught.value.details == ["ghost_value"]


def test_a_typed_double_brace_in_a_value_is_caught_not_executed():
    with pytest.raises(UnresolvedPlaceholders):
        run(complete_case_data(court_city="{{petitioner_name}}"))


# 18 DOCX generation
def test_docx_keeps_the_template_file_and_replaces_its_body(tmp_path):
    template = tmp_path / "template.docx"
    template.write_bytes(docx_template())
    data = build_docx(template, run().blocks)
    document = Document(io.BytesIO(data))
    body = "\n".join(p.text for p in document.paragraphs)
    assert "OLD TEMPLATE BODY TEXT" not in body and "Meena" in body and "15.03.2010" in body
    assert "கடந்த 10.02.2011 Arun என்ற ஆண் குழந்தை பிறந்தது" in body and "{{" not in body
    assert len(document.tables) == 1 and [c.text for c in document.tables[0].rows[1].cells] == [
        "1", "15.03.2010", "Wedding invitation", "அசல்"]
    first_run = document.paragraphs[0].runs[0]
    assert first_run._element.rPr.find(qn("w:rFonts")).get(qn("w:cs")) == "TAU-Marutham"
    assert document.paragraphs[0].alignment is not None


def test_end_to_end_generation_stores_only_a_relative_path(monkeypatch, tmp_path, storage_root):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    template_file = LocalTemplateStorage().save_template_file(docx_template(), "tn_divorce_contested_13_1_ia_tamil", "1.2")
    session = wire(monkeypatch, FakeSession(definitions={uid(1): definition("draft", template_file)}))
    from tests.petition.assistant_helpers import FakeCaseRepo
    repo = FakeCaseRepo(session)
    case = repo.create_case("alice", complete_case_data())
    case.template_id, case.template_version = uid(1), "1.2"
    response = case_service.generate_document(session, "alice", case.id)
    stored = session.documents[response.document_id].file_path
    assert stored == f"generated/{case.id}/{response.document_id}.docx" and not stored.startswith("/")
    assert response.download_url == f"/api/generated-documents/{response.document_id}/download" and case.status == "generated"
    saved = GeneratedStorage().path_for(stored)
    assert "Meena" in "\n".join(p.text for p in Document(str(saved)).paragraphs)
    if sys.platform != "win32":
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600 and stat.S_IMODE(saved.parent.stat().st_mode) == 0o700
    assert response.pending_sections == []  # the grounds come from the incidents the lawyer typed


def _generation_setup(monkeypatch, tmp_path, storage_root, extra=()):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("GENERATED_STORAGE_ROOT", str(tmp_path / "storage" / "generated"))
    template_file = LocalTemplateStorage().save_template_file(docx_template(), "tn_divorce_contested_13_1_ia_tamil", "1.2")
    session = wire(monkeypatch, FakeSession(definitions={uid(1): definition("draft", template_file, extra_sections=extra)}))
    from tests.petition.assistant_helpers import FakeCaseRepo
    case = FakeCaseRepo(session).create_case("alice", complete_case_data())
    case.template_id, case.template_version = uid(1), "1.2"
    return session, case


def test_an_unresolved_placeholder_blocks_the_export_and_writes_nothing(monkeypatch, tmp_path, storage_root):
    session, case = _generation_setup(monkeypatch, tmp_path, storage_root, extra=(EXTRA,))
    with pytest.raises(UnresolvedPlaceholders):
        case_service.generate_document(session, "alice", case.id)
    assert session.documents == {} and not list((tmp_path / "storage").rglob("generated/**/*.docx"))
    assert session.events[-1] == "rollback"


def test_a_failure_after_the_file_is_written_removes_the_file(monkeypatch, tmp_path, storage_root):
    session, case = _generation_setup(monkeypatch, tmp_path, storage_root)

    def boom(**_kwargs):
        raise RuntimeError("database failed after the file was written")
    monkeypatch.setattr(case_service, "GenerateResponse", boom)
    with pytest.raises(RuntimeError):
        case_service.generate_document(session, "alice", case.id)
    assert not list((tmp_path / "storage").rglob("*.docx")) or all(
        "generated" not in str(p) for p in (tmp_path / "storage").rglob("*.docx"))


# 10, 11 draft templates
def test_a_draft_template_cannot_generate_in_production(monkeypatch, tmp_path, storage_root):
    session, case = _generation_setup(monkeypatch, tmp_path, storage_root)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(case_service.TemplateNotUsable):
        case_service.generate_document(session, "alice", case.id)
    assert session.documents == {}


def test_generation_needs_a_selected_template(monkeypatch, tmp_path, storage_root):
    session, case = _generation_setup(monkeypatch, tmp_path, storage_root)
    case.template_id = None
    with pytest.raises(case_service.NoTemplateSelected):
        case_service.generate_document(session, "alice", case.id)


# A4 page and generous spacing
def _built(tmp_path, page_width_cm=21.59, page_height_cm=27.94):
    """A template file on US Letter paper, to prove the output is A4 whatever the template says."""
    from docx.shared import Cm
    base = Document()
    base.sections[0].page_width, base.sections[0].page_height = Cm(page_width_cm), Cm(page_height_cm)
    template = tmp_path / "letter.docx"
    base.save(str(template))
    return Document(io.BytesIO(build_docx(template, run().blocks)))


def test_the_output_is_always_a4_with_court_paper_margins(tmp_path):
    section = _built(tmp_path).sections[0]
    assert (round(section.page_width.cm, 2), round(section.page_height.cm, 2)) == (21.0, 29.7)
    assert (round(section.left_margin.cm, 2), round(section.right_margin.cm, 2)) == (3.0, 2.0)
    assert (round(section.top_margin.cm, 2), round(section.bottom_margin.cm, 2)) == (2.5, 2.0)


def test_paragraphs_have_air_between_lines_and_after_them(tmp_path):
    paragraphs = [p for p in _built(tmp_path).paragraphs if p.text.strip()]
    assert paragraphs and all(p.paragraph_format.line_spacing == 1.25 for p in paragraphs)
    assert all(p.paragraph_format.space_after.pt >= 2 for p in paragraphs)
    body = [p for p in paragraphs if p.alignment == 3]  # justified body text
    assert body and all(p.paragraph_format.space_after.pt == 10 for p in body)


def test_the_court_heading_is_centred_and_bold_and_the_title_is_underlined(tmp_path):
    paragraphs = [p for p in _built(tmp_path).paragraphs if p.text.strip()]
    assert paragraphs[0].alignment == 1 and paragraphs[0].runs[0].bold
    assert any(p.alignment == 1 and p.runs[0].bold and p.runs[0].underline for p in paragraphs)


def test_party_lines_put_the_role_at_the_right_edge(tmp_path):
    lines = [p for p in _built(tmp_path).paragraphs if "\t" in p.text]
    assert lines and all(p.paragraph_format.tab_stops for p in lines)


def test_body_paragraphs_have_a_first_line_indent(tmp_path):
    indented = [p for p in _built(tmp_path).paragraphs if p.paragraph_format.first_line_indent]
    assert indented and all(round(p.paragraph_format.first_line_indent.cm, 2) == 1.27 for p in indented)


def test_text_is_14_point_for_latin_and_tamil_alike(tmp_path):
    run = next(p for p in _built(tmp_path).paragraphs if p.text.strip()).runs[0]
    assert run.font.size.pt == 14 and run._element.rPr.find(qn("w:szCs")).get(qn("w:val")) == "28"


def test_the_documents_table_fits_inside_the_margins(tmp_path):
    table = _built(tmp_path).tables[0]
    widths = [cell.width.cm for cell in table.rows[1].cells]
    assert abs(sum(widths) - (21.0 - 3.0 - 2.0)) < 0.1 and all(w > 1.0 for w in widths)


def test_every_page_has_a_page_number_in_the_footer(tmp_path):
    footer = _built(tmp_path).sections[0].footer
    assert "PAGE" in footer._element.xml and footer.paragraphs[0].alignment == 1
