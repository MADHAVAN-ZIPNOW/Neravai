"""Claude proofreads the finished petition before the lawyer can download it (owner request 2026-11-22).

The filled-in petition (every paragraph, in order) and the case details go to Claude, which returns corrections paragraph by
paragraph: spelling and grammar in the petition's language, broken or run-together sentences, wording that does not fit this
case (one petitioner written as two, a mutual-consent phrase in a contested petition), test or placeholder leftovers, sentences
that contradict the case details (e.g. a dowry sentence when there was no dowry), repeated statements and paragraph numbering.
Edits replace the paragraph's text only, so the Word layout stays. Code guards: an edit may not bring in a number that is not in
the petition or the case details, may not grow a paragraph wildly, and at most a quarter of the paragraphs may be removed; an edit
that fails is dropped and the original line kept. Off or failing Claude = the petition as rendered. Nothing sent is logged.
"""
import re
from dataclasses import replace
from typing import Optional

from app.core.claude_subscription import RunQuery
from app.petition.services import case_facts as cf
from app.petition.services import claude_writer
from app.petition.services.template_renderer import Block, Paragraph

NUMBERS = re.compile(r"\d+")
MAX_GROWTH = 1.8
MAX_REMOVED_SHARE = 0.25
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["edits", "remove", "notes"],
          "properties": {
              "edits": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["index", "text"],
                                                    "properties": {"index": {"type": "integer"}, "text": {"type": "string"}}}},
              "remove": {"type": "array", "items": {"type": "integer"}},
              "notes": {"type": "array", "items": {"type": "string"}}}}
SYSTEM = """You are a senior advocate in Tamil Nadu proofreading a petition before it is filed. You get the petition paragraph by
paragraph ([index] text) and the case details the lawyer gave. Correct it so it reads as a careful advocate would file it:
- spelling, grammar and case endings in the petition's own language (Tamil legal register or Indian court English);
- broken, run-together or half-finished sentences; a sentence that has a value pasted into it awkwardly;
- wording that does not fit THIS case: singular/plural petitioners, mutual-consent wording in a contested petition, wrong gender;
- sentences that contradict the case details (e.g. dowry, children or property described when the details say there were none):
  remove them or correct them; leftover test or placeholder text such as TEST-VALUE, {{...}} or [....]: remove;
- the same statement repeated in two places, unnumbered paragraphs inside a numbered list, numbering gaps.
Signature lines (வழக்கறிஞர் / Advocate, மனுதாரர் / Petitioner) are normal where a part of the petition ends; remove only exact
repeats that serve no part. Never add a fact, name, date, number, amount or allegation that is not in the petition or the case
details, never change one except to fix an obvious typo, and keep the firm's legal wording unless it is wrong. Return only the
paragraphs you change (with their full new text), the indexes to remove, and short notes for the lawyer about anything you could
not fix (missing information, doubtful wording). If nothing needs changing, return empty lists."""


def _numbers(text: str) -> set[str]:
    return set(NUMBERS.findall(text))


def proofread(blocks: list[Block], values: dict, run_query: Optional[RunQuery] = None) -> tuple[list[Block], list[str]]:
    """The petition with Claude's checked corrections, and Claude's notes for the lawyer. Unchanged when Claude is off or fails."""
    lines = [(i, b) for i, b in enumerate(blocks) if isinstance(b, Paragraph) and b.text.strip()]
    if not lines:
        return blocks, []
    details = "\n".join(f"- {k}: {v}" for k, v in values.items()
                        if not cf.is_blank(v) and not str(k).endswith("_approved"))[:6000]
    petition = "\n".join(f"[{i}] {b.text}" for i, b in lines)
    answer = claude_writer.ask_json(SYSTEM, f"CASE DETAILS:\n{details}\n\nPETITION:\n{petition}", SCHEMA, run_query, effort="high")
    if not isinstance(answer, dict):
        return blocks, []
    allowed = _numbers(petition) | _numbers(details)
    by_index = dict(lines)
    out = list(blocks)
    for edit in answer.get("edits", []):
        index, text = edit.get("index"), str(edit.get("text", "")).strip()
        old = by_index.get(index)
        if old is None or not text or not _numbers(text) <= allowed or len(text) > MAX_GROWTH * len(old.text) + 40:
            continue  # unknown line, an invented number, or a rewrite far beyond a correction: keep the original
        out[index] = replace(old, text=text)
    removals = [i for i in dict.fromkeys(answer.get("remove", [])) if i in by_index]
    if len(removals) <= max(2, MAX_REMOVED_SHARE * len(lines)):  # a short petition may still lose a stray line or two
        out = [b for i, b in enumerate(out) if i not in set(removals)]
    notes = [str(n).strip()[:300] for n in answer.get("notes", []) if str(n).strip()][:8]
    return out, notes
