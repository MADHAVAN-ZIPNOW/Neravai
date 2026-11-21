"""Tamil and mixed Tamil-English evaluation.

`LanguageEvaluator` checks that the pipeline detected the question's language (the dataset label is the truth: a mixed question read as
English gets English-only refusal wording and the wrong retrieval behaviour). `scorecard` reports, SEPARATELY per dataset language:
retrieval recall and precision, answer correctness, citation validity, exact-quote validity, grounding, cross-source blending, refusal
correctness, detection accuracy and cross-language retrieval.

Tamil and mixed results on the invented corpus are SEED-CORPUS SMOKE RESULTS: a handful of made-up questions says nothing about real Tamil
quality. The label stays until lawyer-approved Tamil questions are in the dataset.
"""
from typing import Dict, List, Optional, Sequence, Tuple

from app.rag.answer_eval.aggregate import LANGUAGES, check_rate, metric_mean
from app.rag.answer_eval.records import Check, Number, Observation, QuestionRecord

SEED_LABEL = "seed-corpus smoke result (invented questions, author labels): NOT a measure of real Tamil or mixed-language quality"
LAWYER_LABEL = "lawyer-approved questions"
CITATION_CHECKS = ("citation.exists", "citation.shown_to_model", "citation.quote_in_prompt_evidence", "citation.quote_in_original_chunk",
                   "citation.supports_claim", "citation.metadata_correct")
QUOTE_CHECKS = ("citation.quote_in_prompt_evidence", "citation.quote_in_original_chunk")
REFUSAL_STATUSES = ("insufficient", "advice_not_permitted", "unavailable")


class LanguageEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        q = obs.question
        analysed = [ctx.analysis for ctx in obs.contexts if ctx.analysis is not None]
        if not analysed:  # query understanding is off (the A3-only profile): nothing was detected, so nothing can be misdetected
            return {"language.detected": Check(None, "not_run")}, {}
        detected = analysed[0].language
        if q.language == "unknown":
            return {"language.detected": Check(None, detected)}, {}
        return {"language.detected": Check(detected == q.language, detected)}, {}


def all_pass(records: Sequence[QuestionRecord], names: Sequence[str]) -> Optional[float]:
    applicable = [r for r in records if any(r.checks.get(n, {}).get("passed") is not None for n in names)]
    if not applicable:
        return None
    ok = sum(1 for r in applicable if all(r.checks.get(n, {}).get("passed") is not False for n in names))
    return round(ok / len(applicable), 3)


def scorecard(records: Sequence[QuestionRecord], origin: str, approved_languages: Sequence[str] = ()) -> Dict[str, dict]:
    """One row per dataset language, fresh runs only. `approved_languages`: languages that have lawyer-approved questions in this run."""
    out: Dict[str, dict] = {}
    fresh = [r for r in records if r.pass_name == "fresh"]
    for language in LANGUAGES:
        rows: List[QuestionRecord] = [r for r in fresh if r.language == language]
        if not rows:
            continue
        refusals = [r for r in rows if r.expected_status in REFUSAL_STATUSES]
        out[language] = {
            "label": LAWYER_LABEL if origin == "lawyer" and language in approved_languages else SEED_LABEL,
            "runs": len(rows), "questions": len({r.question_id for r in rows}),
            "retrieval_recall": metric_mean(rows, "recall"), "retrieval_precision": metric_mean(rows, "precision"),
            "context_recall": metric_mean(rows, "context_recall"),
            "answer_correctness": check_rate(rows, "generation.correct"), "completeness": metric_mean(rows, "completeness"),
            "citation_validity": all_pass(rows, CITATION_CHECKS), "exact_quote_validity": all_pass(rows, QUOTE_CHECKS),
            "grounding_faithfulness": metric_mean(rows, "faithfulness"),
            "blending_free": check_rate(rows, "generation.no_blending"), "blended_claims": metric_mean(rows, "blended_claims"),
            "refusal_correctness": all_pass(refusals, ("outcome.status", "outcome.refusal_reason", "refusal.wording_language")) if refusals else None,
            "detection_accuracy": check_rate(rows, "language.detected"),
            "cross_language_found": check_rate(rows, "retrieval.cross_language_found"),
            "answer_language": check_rate(rows, "generation.language"),
            "pass_rate": round(sum(1 for r in rows if r.passed) / len(rows), 3)}
    return out
