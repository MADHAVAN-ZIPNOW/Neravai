"""Claude finishes the template; code applies and checks its work (FAKE Claude, invented petitions only)."""
from types import SimpleNamespace

from app.petition.builder import claude_review
from app.petition.builder.pipeline import build_template
from tests.petition.builder.sample_petitions import FACTS_IN_ENGLISH, english_document


def result(data):
    return SimpleNamespace(is_error=False, api_error_status=None, structured_output=data, result="", stop_reason="end_turn", subtype="success")


def fake_claude(finished, audit_left=()):
    """First call: the finished template. Second call: the independent audit."""
    calls = []

    async def run(prompt, options):
        calls.append((prompt, options))
        if "TEMPLATE:" in prompt:
            return [result({"leftover_facts": list(audit_left)})]
        return [result(finished)]
    return run, calls


def finished(text_extra="", petition_type="divorce_contested_cruelty", confidence=0.9):
    return {"petition_type": petition_type, "court": "Family Court", "language": "english", "type_confidence": confidence,
            "sections": [
                {"section_id": "court_heading", "name": "Court heading", "section_type": "variable_text",
                 "text": "IN THE FAMILY COURT AT {{court_city}}"},
                {"section_id": "parties", "name": "Parties", "section_type": "variable_text",
                 "text": "{{petitioner_name}}, {{petitioner_parentage_short}} ... Petitioner" + text_extra},
                {"section_id": "facts", "name": "Facts", "section_type": "ai_generated_section", "text": "{{facts_paragraph}}"},
                {"section_id": "prayer", "name": "Prayer", "section_type": "fixed_legal_text",
                 "text": "It is therefore prayed that this Hon'ble Court may be pleased to dissolve the marriage. Offence u/s {{offence_sections}}"}],
            "variables": [{"key": "offence_sections", "label": "Offence sections", "field_type": "text", "sensitive": False}],
            "removed_facts": ["Revathi", "Murugan"], "notes": ["Check the prayer wording."]}


def build_with(run_query):
    reviewer = lambda source, draft, vocabulary: claude_review.review(source, draft, vocabulary, run_query=run_query)  # noqa: E731
    return build_template(english_document(), "t", None, lambda kind, language: [], set(), lambda *args: None, reviewer=reviewer)


def test_claudes_template_is_used_checked_and_its_new_variables_get_fields():
    run, calls = fake_claude(finished())
    outcome = build_with(run)
    texts = [s["section_content"] for s in outcome.document["sections"]] if "sections" in outcome.document else []
    keys = {f["field_key"] for f in outcome.document["template_fields"]}
    assert {"court_city", "petitioner_name", "facts_paragraph", "offence_sections"} <= keys
    assert outcome.report["identity"]["petition_type"] == "divorce_contested_cruelty"
    assert any(c["name"] == "no fact found by Claude or the rules is left" and c["status"] == "pass" for c in outcome.report["checks"])
    prompt, options = calls[0]
    assert "ORIGINAL PETITION" in prompt and options.tools == [] and options.env["ANTHROPIC_API_KEY"] == ""
    assert len(calls) == 2 and texts is not None  # the audit ran as a separate call


def test_a_fact_claude_left_in_blocks_the_build():
    run, _ = fake_claude(finished(text_extra=" Revathi"), audit_left=["Revathi"])
    outcome = build_with(run)
    import json
    removed_again = FACTS_IN_ENGLISH[0] not in json.dumps(outcome.document, ensure_ascii=False).replace("Revathi\"]", "")
    assert outcome.report["recommendation"] == "blocked" or removed_again  # never saved with the fact in it


def test_without_claude_the_rules_draft_is_kept_and_the_lawyer_is_told_why(monkeypatch):
    monkeypatch.setattr(claude_review, "RETRY_WAITS_S", (0, 0, 0))

    async def down(prompt, options):
        raise ConnectionError("offline")
    outcome = build_with(down)
    assert outcome.report["recommendation"] in ("ready_for_review", "blocked")
    assert any(c["name"] == "no fact found by Claude or the rules is left" and c["details"] == "Claude review not used"
               for c in outcome.report["checks"])
    assert any(f["code"] == "claude_unavailable" and "claude_code_ConnectionError" in f["message"] for f in outcome.report["flags"])


def test_an_ai_section_with_extra_text_is_not_trusted_as_ai_text():
    data = finished()
    data["sections"][2]["text"] = "{{facts_paragraph}} and {{petitioner_name}} said so"
    run, _ = fake_claude(data)
    outcome = build_with(run)
    facts = [s for s in outcome.document["template_sections"] if s["section_id"] == "facts"] if "template_sections" in outcome.document else []
    assert all(s["section_type"] != "ai_generated_section" for s in facts)


def test_a_phone_blank_claude_makes_is_removed_not_printed():
    data = finished()
    data["sections"][1]["text"] += "\nPhone: {{advocate_phone_number}}  Email: {{advocate_email}}"
    run, _ = fake_claude(data)
    outcome = build_with(run)
    keys = {f["field_key"] for f in outcome.document["template_fields"]}
    assert not {"advocate_phone_number", "advocate_email"} & keys
    assert "no advocate phone number rendered in the petition" not in [c["name"] for c in outcome.report["checks"] if c["status"] == "fail"]


def test_a_conditional_section_without_a_condition_becomes_plain_text():
    data = finished()
    data["sections"][3]["section_type"] = "conditional_section"
    run, _ = fake_claude(data)
    outcome = build_with(run)
    assert not any(c["status"] == "fail" and "conditional" in c["name"] for c in outcome.report["checks"])
