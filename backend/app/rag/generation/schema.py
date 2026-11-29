"""The JSON schema the model's answer must follow (structured output), built per request.

The source ids are an `enum` of the ids that are really in the prompt, so the model cannot even write a citation to a source it was not
given. Every citation carries its own quote, so a quote can never be stitched together from two sources. The schema is a hard guard on the
shape; correctness of citations and quotes is still checked in code afterwards (verification/).
"""
from typing import Any, Dict, Sequence

from app.rag.settings import RagSettings

STATUSES = ["answered", "insufficient_evidence", "conflicting_evidence"]
REFUSAL_REASONS = ["none", "not_in_sources", "question_unclear", "advice_not_permitted", "unsafe_request"]
CONFIDENCES = ["high", "medium", "low"]
MAX_CLAIM_CHARS = 300
MAX_QUOTE_CHARS = 300
MAX_CITATIONS_PER_CLAIM = 3
MAX_FOLLOW_UP_CHARS = 160


def answer_schema(source_ids: Sequence[str], settings: RagSettings) -> Dict[str, Any]:
    ids = {"type": "string", "enum": list(source_ids)}
    citation = {
        "type": "object",
        "properties": {"source_id": ids, "quote": {"type": "string", "minLength": settings.min_quote_chars, "maxLength": MAX_QUOTE_CHARS}},
        "required": ["source_id", "quote"],
        "additionalProperties": False,
    }
    claim = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "minLength": 1, "maxLength": MAX_CLAIM_CHARS},
            "citations": {"type": "array", "items": citation, "minItems": 1, "maxItems": MAX_CITATIONS_PER_CLAIM},
        },
        "required": ["text", "citations"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {  # order matters for the model: decide the status first, then write the claims, then judge confidence
            "status": {"type": "string", "enum": STATUSES},
            "refusal_reason": {"type": "string", "enum": REFUSAL_REASONS},
            "claims": {"type": "array", "items": claim, "maxItems": settings.answer_max_claims},
            "conflicting_source_ids": {"type": "array", "items": ids, "maxItems": 4},
            "confidence": {"type": "string", "enum": CONFIDENCES},
            "follow_up_questions": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": MAX_FOLLOW_UP_CHARS}, "maxItems": 4},
        },
        "required": ["status", "refusal_reason", "claims", "conflicting_source_ids", "confidence", "follow_up_questions"],
        "additionalProperties": False,
    }
