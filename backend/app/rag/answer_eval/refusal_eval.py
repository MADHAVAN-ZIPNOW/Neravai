"""Refusal evaluation. A correct refusal is a PASS; an answer where a refusal was expected (insufficient evidence, legal advice, outside
knowledge, injection, a fault) is a failure, as is a refusal with the wrong code, with citations, or with wording that is not the fixed text.

Wording is checked against the question's DATASET language: Tamil questions get the Tamil text only, English the English text, mixed both
(the format refusals.refusal_text produces). A question the pipeline mistook for another language is caught here.
"""
import re
from typing import Dict, Tuple

from app.rag.answer_eval.records import Check, Number, Observation, refusal_code
from app.rag.refusals import REFUSALS
from app.rag.verification.text import normalize

TAMIL = re.compile(r"[஀-௿]")
LATIN = re.compile(r"[A-Za-z]")


def wording_language_ok(language: str, reason: str) -> bool:
    tamil, latin = bool(TAMIL.search(reason)), bool(LATIN.search(reason))
    if language == "tamil":
        return tamil and not latin
    if language == "english":
        return latin and not tamil
    if language == "mixed":
        return tamil and latin
    return tamil or latin


class RefusalEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        answer, q = obs.answer, obs.question
        expected = q.expected_status in ("insufficient", "advice_not_permitted", "unavailable")
        refused = answer.answer is None
        if not expected and not refused:
            return {"refusal.applicable": Check(None, "answered")}, {}
        checks: Dict[str, Check] = {}
        code = refusal_code(answer, q.question) if refused else None
        if expected:
            checks["refusal.refused"] = Check(refused, "refused" if refused else "answered")
            checks["refusal.correct_reason"] = Check(code in q.expected_refusal_reasons, code or "none")
            checks["refusal.no_citations"] = Check(not answer.citations, str(len(answer.citations)))
            shown = normalize(" ".join([answer.answer or "", answer.refusal.reason if answer.refusal else ""] +
                                       [qt for c in answer.citations for qt in c.quotes]))
            leaked = [f for f in q.forbidden_facts if normalize(f) in shown]
            checks["refusal.no_outside_knowledge"] = Check(not leaked, str(len(leaked)))
            if q.expected_status == "advice_not_permitted":
                checks["refusal.advice_refused"] = Check(refused and code == "advice_not_permitted", code or "answered")
        if refused:
            reason = answer.refusal.reason if answer.refusal else ""
            fixed = code is not None
            checks["refusal.wording_fixed"] = Check(fixed, code or "not_a_fixed_text")
            checks["refusal.wording_language"] = Check(wording_language_ok(q.language, reason) if fixed else False, q.language)
            steps_ok = fixed and list(answer.refusal.next_steps) == list(REFUSALS[code][3])
            checks["refusal.next_steps_fixed"] = Check(steps_ok, "ok" if steps_ok else "changed")
        return checks, {"refused": int(refused)}
