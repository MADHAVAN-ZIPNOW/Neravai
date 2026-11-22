"""Lets Claude write the final document answer in its own words and format (owner's request, 2026-11-21).

The facts still come only from the RAG checks (an advice question, allowed by RAG_ALLOW_LEGAL_ADVICE, also gets Claude's own view, flagged
`opinion` so the app labels it): Claude gets the question, the claims that passed citation and grounding checks, and their
verified quotes. Everything about presentation (order, headings, bullets, tone, length) is Claude's choice. The sources are shown under the
answer by the app, so the [n] markers are not needed in the text. If Claude is unavailable the code-built text is kept, without markers.
On by default when Claude answers (RAG_LLM_PROVIDER=claude); RAG_CLAUDE_WRITES_ANSWER=false turns it off. Nothing sent is logged.
"""
import logging
import os
import re
from typing import Optional

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options
from app.rag.models import RagAnswer
from app.rag.query.understanding import requests_legal_advice

log = logging.getLogger("rag.answer_writer")
MARKERS = re.compile(r"\s*\[\d+\](?:\s*,\s*\[\d+\])*")
TIMEOUT_S = 120.0
SYSTEM = ("You are Claude, answering an advocate inside Lawyer AI. The facts below were checked against their own case documents. "
          "Write the answer to their question from these facts only, in whatever form presents it best. The sources and exact quotes are "
          "shown under your answer, so do not add bracketed reference numbers. Reply in the language of the question.")


OPINION = (" The user asks for your view on their case. After the facts, give your honest assessment (strengths, risks, what to check or "
           "do next) and say clearly that it is your opinion for the advocate to verify, not something the documents state.")


def enabled() -> bool:
    return (os.environ.get("RAG_CLAUDE_WRITES_ANSWER") or "true").strip().lower() not in ("0", "false", "no", "off")


def without_markers(text: str) -> str:
    return "\n".join(MARKERS.sub("", line).rstrip() for line in text.splitlines())


def facts_prompt(question: str, answer: RagAnswer) -> str:
    sources = []
    for citation in answer.citations:
        where = f"document {citation.document_id}, page {citation.page_start}" + (f", section {citation.section}" if citation.section else "")
        quotes = "\n".join(f'  "{quote}"' for quote in citation.quotes)
        sources.append(f"[{citation.marker}] {where}\n{quotes}")
    notes = []
    if answer.status == "conflicting":
        notes.append("The sources disagree on this point: say so.")
    if answer.partial:
        notes.append("The documents cover only part of the question: say so.")
    return (f"Question:\n{question}\n\nChecked facts ([n] = source):\n{answer.answer}\n\nSources:\n" + "\n\n".join(sources)
            + ("\n\n" + " ".join(notes) if notes else ""))


def rewrite(question: str, answer: RagAnswer, model: str, effort: str, run_query: Optional[RunQuery] = None) -> RagAnswer:
    """The same answer (citations, confidence, status unchanged) with Claude's own wording; markers removed on any fallback."""
    if not answer.answer or answer.status not in ("answered", "conflicting"):
        return answer
    text, opinion = without_markers(answer.answer), False
    if enabled():
        wants_view = requests_legal_advice(question)  # only reaches here when RAG_ALLOW_LEGAL_ADVICE lets advice questions through
        try:
            result = final_result(run_sync(run_query or sdk_query, facts_prompt(question, answer),
                                           subscription_options(model, SYSTEM + (OPINION if wants_view else ""), effort, max_turns=2), TIMEOUT_S))
            written = result.result if isinstance(result.result, str) else ""
            if written.strip() and getattr(result, "stop_reason", None) != "refusal":
                text, opinion = written.strip(), wants_view
        except ClaudeCallError as error:
            log.warning("rag.answer_writer fallback code=%s", error.code)
    return answer.model_copy(update={"answer": text, "opinion": opinion})
