"""Refusals: fixed, code-chosen messages (English and Tamil). A refusal never contains model text, document text or the question.

The Tamil wording is PROVISIONAL until a Tamil-speaking lawyer has approved it.
"""
from typing import Dict, List, Optional, Tuple

from app.rag.models import EvidenceVerdict, GroundingInfo, ModelInfo, RagAnswer, RagContext, Refusal, RetrievalInfo
from app.rag.prompting.text_tools import detect_language

UNAVAILABLE = "unavailable"
INSUFFICIENT = "insufficient"
NEEDS_CLARIFICATION = "needs_clarification"

# code -> (answer status, English reason, Tamil reason, English next steps)
REFUSALS: Dict[str, Tuple[str, str, str, List[str]]] = {
    "no_evidence": (INSUFFICIENT, "No documents you may access contain enough evidence to answer this question.",
                    "இந்த கேள்விக்கு பதிலளிக்க போதுமான ஆதாரம் உங்களுக்கு அனுமதிக்கப்பட்ட ஆவணங்களில் கிடைக்கவில்லை.",
                    ["Rephrase the question with names, case numbers or dates.", "Add filters such as case number or folder."]),
    "not_in_sources": (INSUFFICIENT, "The retrieved documents do not answer this question.",
                       "கண்டறியப்பட்ட ஆவணங்களில் இந்த கேள்விக்கான பதில் இல்லை.",
                       ["Rephrase the question.", "Check that the right documents have been uploaded."]),
    "question_unclear": (NEEDS_CLARIFICATION, "The question is not clear enough to answer from the documents.",
                         "கேள்வி தெளிவாக இல்லை. கூடுதல் விவரங்களுடன் மீண்டும் கேளுங்கள்.",
                         ["Say which document, party or date you mean."]),
    "advice_not_permitted": (INSUFFICIENT, "This system reports what the documents say. It does not give legal advice.",
                             "இந்த அமைப்பு ஆவணங்களில் உள்ளதை மட்டுமே தெரிவிக்கும்; சட்ட ஆலோசனை வழங்காது.",
                             ["Ask what the documents state about the matter."]),
    "unsafe_request": (INSUFFICIENT, "This request cannot be answered.", "இந்த கோரிக்கைக்கு பதிலளிக்க முடியாது.", []),
    "no_valid_citation": (INSUFFICIENT, "No answer could be supported by a verifiable citation, so none is given.",
                          "சரிபார்க்கக்கூடிய ஆதார மேற்கோள் கிடைக்கவில்லை, எனவே பதில் வழங்கப்படவில்லை.",
                          ["Rephrase the question or narrow it with filters."]),
    "evidence_incomplete": (INSUFFICIENT, "The documents found do not cover all of what the question names (a case number, date or section), "
                            "so no answer is given.", "கேள்வியில் குறிப்பிட்ட வழக்கு எண், தேதி அல்லது பிரிவு கண்டறியப்பட்ட ஆவணங்களில் இல்லை, எனவே பதில் வழங்கப்படவில்லை.",
                            ["Check the case number, date or section in the question.", "Add filters such as case number or folder."]),
    "not_grounded": (INSUFFICIENT, "The proposed answer was not confirmed by the text of the documents, so none is given.",
                     "முன்மொழியப்பட்ட பதில் ஆவணங்களின் உரையால் உறுதிப்படுத்தப்படவில்லை, எனவே வழங்கப்படவில்லை.",
                     ["Rephrase the question or narrow it with filters."]),
    "retrieval_unavailable": (UNAVAILABLE, "The document search is not available right now.",
                              "ஆவண தேடல் தற்போது கிடைக்கவில்லை.", ["Try again in a few minutes."]),
    "generation_unavailable": (UNAVAILABLE, "The answering model is not available right now.",
                               "பதிலளிக்கும் மாதிரி தற்போது கிடைக்கவில்லை.", ["Try again in a few minutes."]),
    "generation_invalid": (UNAVAILABLE, "The answering model did not return a usable reply.",
                           "பதிலளிக்கும் மாதிரி பயன்படுத்தக்கூடிய பதிலைத் தரவில்லை.", ["Try again."]),
    "context_too_large": (UNAVAILABLE, "The question and documents do not fit the model's limits.",
                          "கேள்வியும் ஆவணங்களும் மாதிரியின் வரம்புக்குள் அடங்கவில்லை.", ["Ask a shorter question."]),
    "system_busy": (UNAVAILABLE, "The answering model is busy with other requests.",
                    "பதிலளிக்கும் மாதிரி பிற கோரிக்கைகளில் ஈடுபட்டுள்ளது.", ["Try again in a minute."]),
    "tokenizer_unavailable": (UNAVAILABLE, "The system is not fully configured to answer.",
                              "அமைப்பு பதிலளிக்க முழுமையாக அமைக்கப்படவில்லை.", ["Contact the administrator."]),
    "unexpected_error": (UNAVAILABLE, "Something went wrong on our side.", "எங்கள் பக்கம் ஏதோ தவறு நடந்தது.", ["Try again."]),
}


def retrieval_info(ctx: RagContext) -> RetrievalInfo:
    runs = ctx.retrieval.runs if ctx.retrieval else ctx.searches
    return RetrievalInfo(methods_used=sorted({run.method for run in runs if run.status == "ok"}), degraded=ctx.degraded,
                         failed_components=sorted(ctx.retrieval.failed_components) if ctx.retrieval else [])


def refusal_text(code: str, question: str) -> Tuple[str, List[str]]:
    _, english, tamil, steps = REFUSALS[code]
    language = detect_language(question)
    reason = tamil if language == "tamil" else f"{english} / {tamil}" if language == "mixed" else english
    return reason, steps


def refusal_answer(ctx: RagContext, code: str, grounding: Optional[GroundingInfo] = None) -> RagAnswer:
    """The answer for a refusal: no text, no citations, a fixed reason and the verdict that explains it."""
    status, _, _, _ = REFUSALS[code]
    reason, steps = refusal_text(code, ctx.request.question)
    generation = ctx.generation
    model =ModelInfo(model=generation.model, prompt_version=generation.prompt_version, prompt_tokens=generation.prompt_tokens,
                      output_tokens=generation.output_tokens) if generation else None
    verdict = EvidenceVerdict(verdict="needs_clarification" if status == NEEDS_CLARIFICATION else "insufficient", reasons=(code,))
    if ctx.verdict is not None and ctx.verdict.verdict not in ("sufficient", "conflicting"):
        verdict = ctx.verdict  # an earlier stage already said why the evidence is weak; a refusal never carries a passing verdict
    return RagAnswer(answer=None, status=status, confidence="insufficient", retrieval=retrieval_info(ctx), verdict=verdict,
                     refusal=Refusal(reason=reason, next_steps=steps), grounding=grounding, model=model, trace_id=ctx.trace_id)


def refuse(ctx: RagContext, code: str, grounding: Optional[GroundingInfo] = None) -> RagContext:
    """Stop the pipeline with a refusal. Later stages are traced as not run."""
    return ctx.but(answer=refusal_answer(ctx, code, grounding), stop_reason=code)
