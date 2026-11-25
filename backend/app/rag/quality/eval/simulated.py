"""A deterministic, extractive stand-in for the model, used by the evaluation so that runs are fast and repeatable.

It reads the sources in the real prompt, picks the source whose text best covers the question, and quotes its best sentence or table row
verbatim. It never blends sources and never invents, so with it the citation, quote and refusal metrics measure the PIPELINE (which evidence
reached the prompt, and whether the A3 checks accept it), not the model. Model behaviour (blending, conflict disclosure) needs the real model (Claude).
"""
import json
import re
from typing import List, Tuple

from app.rag.generation.llm_types import LlmReply
from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import number_runs

SOURCE = re.compile(r"=== SOURCE (S\d+) ===\n.*?\ntext:\n(.*?)\n=== END SOURCE \1 ===", re.S)
QUESTION = re.compile(r"<<<QUESTION [0-9a-f]+>>>\n(.*?)\n<<<END QUESTION", re.S)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z஀-௿])|\n+")
MIN_COVERAGE = 0.34


def units(text: str) -> List[str]:
    return [u.strip() for u in SENTENCE_BREAK.split(text) if len(u.strip()) >= 12 and not u.strip().startswith("[")]


def score(question: str, unit: str) -> float:
    terms = content_terms(question)
    named = number_runs(question)
    bonus = 0.5 if named and named <= number_runs(unit) else 0.0
    return coverage(terms, unit) + bonus


class SimulatedLlm:
    model = "simulated-extractive"

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: list, schema: dict) -> LlmReply:
        self.calls += 1
        user = messages[1]["content"]
        question = QUESTION.search(user).group(1)
        best: Tuple[float, str, str] = (0.0, "", "")
        for source_id, text in SOURCE.findall(user):
            for unit in units(text):
                value = score(question, unit)
                if value > best[0]:
                    best = (value, source_id, unit)
        if best[0] < MIN_COVERAGE:
            reply = {"status": "insufficient_evidence", "refusal_reason": "not_in_sources", "claims": [], "conflicting_source_ids": [],
                     "confidence": "low"}
        else:
            reply = {"status": "answered", "refusal_reason": "none", "claims": [{"text": best[2], "citations": [{"source_id": best[1], "quote": best[2]}]}],
                     "conflicting_source_ids": [], "confidence": "medium"}
        return LlmReply(text=json.dumps(reply, ensure_ascii=False), model=self.model, prompt_tokens=0, output_tokens=0, latency_ms=0.0)
