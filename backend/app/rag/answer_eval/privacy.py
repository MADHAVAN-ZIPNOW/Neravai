"""The sensitive strings one evaluated run saw, kept IN MEMORY so a report can be refused if any of them would be written.

Collected: the question and every expectation text of the dataset (facts, quotes, parties, notes), the answer's lines and quotes, the text of
every candidate and evidence item (whole and sentence by sentence, so a partial leak is caught too), and the A4 rewrites, extra queries,
sub-questions and entity values. Nothing here is ever logged or written.
"""
import re
from typing import Iterable, Set

from app.rag.answer_eval.records import Observation

SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")


def pieces(text: str) -> Set[str]:
    text = (text or "").strip()
    if not text:
        return set()
    return {text} | {s.strip() for s in SENTENCES.split(text) if len(s.strip()) >= 12}


def sensitive_strings(obs: Observation) -> Set[str]:
    q, answer = obs.question, obs.answer
    found: Set[str] = set()
    expectation: Iterable[str] = ([q.question, q.expected_answer or "", q.notes or "", q.review.comment or ""] + q.key_facts + q.required_evidence
                                  + q.forbidden_facts + [x for quotes in q.expected_quotes.values() for x in quotes]
                                  + [r.quote or "" for r in list(q.sources) + list(q.forbidden)]
                                  + [v for a in q.attributions for v in [a.fact, a.party] + a.other_parties])
    for text in expectation:
        found |= pieces(text)
    found |= pieces(answer.answer or "")
    found |= {qt for c in answer.citations for qt in c.quotes}
    for ctx in obs.contexts:
        found |= pieces(ctx.request.question)
        for candidate in ctx.candidates:
            found |= pieces(candidate.content)
        if ctx.evidence is not None:
            for item in ctx.evidence.items:
                found |= pieces(item.text) | pieces(item.original_text)
        if ctx.analysis is not None:
            a = ctx.analysis
            for text in [a.rewrite or ""] + list(a.extra_queries) + list(a.sub_questions) + [e.value for e in a.entities]:
                found |= pieces(text)
    for facts in obs.facts.values():
        found |= pieces(facts.content)
    return {s for s in found if s.strip()}
