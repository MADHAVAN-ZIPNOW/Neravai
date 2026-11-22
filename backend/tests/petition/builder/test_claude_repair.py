"""Claude repairs its own template when the checks find a problem; code re-checks everything (FAKE Claude, invented petitions)."""
from types import SimpleNamespace

from app.petition.builder import claude_repair, claude_review
from app.petition.builder.pipeline import build_template
from tests.petition.builder.sample_petitions import english_document
from tests.petition.builder.test_claude_review import finished


def result(data):
    return SimpleNamespace(is_error=False, api_error_status=None, structured_output=data, result="", stop_reason="end_turn", subtype="success")


def fake(first, repaired, audits, kept=()):
    """Review -> `first`; repair -> `repaired`; each audit returns the next list in `audits`."""
    calls, audit_answers = [], list(audits)

    async def run(prompt, options):
        calls.append(prompt)
        if "PROBLEMS FOUND BY THE CHECKS" in prompt:
            return [result({"sections": repaired["sections"], "variables": repaired["variables"], "removed_facts": ["Revathi"],
                            "kept_legal_wording": [{"text": k, "reason": "statutory"} for k in kept]})]
        if prompt.startswith("TEMPLATE:"):
            return [result({"leftover_facts": audit_answers.pop(0) if audit_answers else []})]
        return [result(first)]
    return run, calls


def build(run):
    reviewer = lambda s, d, v: claude_review.review(s, d, v, run_query=run)  # noqa: E731
    repairer = lambda s, sections, problems: claude_repair.repair(s, sections, problems, run_query=run)  # noqa: E731
    return build_template(english_document(), "t", None, lambda k, l: [], set(), lambda *a: None, reviewer=reviewer, repairer=repairer)


def test_a_fact_claude_left_is_sent_back_fixed_and_the_build_passes():
    leaky = finished(text_extra=" Zarvona Street")  # a fact the rules do not know: only Claude's audit can find it
    run, calls = fake(leaky, finished(), audits=[["Zarvona Street"], []])
    outcome = build(run)
    assert any("PROBLEMS FOUND BY THE CHECKS" in c and "Zarvona Street" in c for c in calls)
    check = next(c for c in outcome.report["checks"] if c["name"] == "no fact found by Claude or the rules is left")
    assert check["status"] == "pass" and outcome.report["recommendation"] == "ready_for_review"
    assert any(f["code"] == "claude_repaired" for f in outcome.report["flags"])


def test_a_statutory_amount_is_kept_only_when_the_fresh_audit_is_clean():
    from app.petition.builder.claude_review import Review
    from app.petition.builder.model import TemplateSegment
    from app.petition.builder.verify import Check

    sections = [TemplateSegment("fee", "Court fee", "fixed_legal_text", "A court fee of Rs. 50,000/- is paid.", "", [])]
    failing = [Check(claude_repair.PATTERNS, "fail", "amount x1")]

    def review(leftovers):
        return Review(sections=[], variables=[], removed_facts=[], petition_type="", court="", language="", type_confidence=0,
                      leftovers=leftovers)
    kept = claude_repair.adjust_checks(failing, sections, review([]), ["50,000"])
    assert kept[0].status == "warn" and "confirm" in kept[0].details  # kept, shown to the lawyer, not blocked
    assert claude_repair.adjust_checks(failing, sections, review(["50,000"]), ["50,000"])[0].status == "fail"  # audit disagrees
    assert claude_repair.adjust_checks(failing, sections, review([]), [])[0].status == "fail"  # Claude did not vouch for it


def test_without_a_problem_claude_is_not_asked_to_repair():
    run, calls = fake(finished(), finished(), audits=[[]])
    build(run)
    assert not any("PROBLEMS FOUND BY THE CHECKS" in c for c in calls)
