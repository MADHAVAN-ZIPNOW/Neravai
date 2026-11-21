"""Conflict evaluation, for questions whose sources disagree (two dates, two amounts, two legal positions, or one document contradicting
itself).

- disclosed:              the answer is "conflicting" or carries the conflict notice.
- both_sides_cited:       every side is cited (a chunk of that side's reference).
- sides_quoted_exactly:   each side's citation has a quote found word for word in the text shown to the model and in the original chunk.
- not_silently_resolved:  an answer that states facts but does not disclose and cite every side fails; a refusal fails only when the A4
                          code check was expected to find the conflict (it must then disclose it even if the model refuses).
- code_disclosure:        when the code check is expected to find it (two documents, dates or amounts), the answer must disclose it.
- no_blending:            no claim joins a side with a source outside the question's sources.
"""
from typing import Dict, Set, Tuple

from app.rag.answer_eval.claims import parse_claims
from app.rag.answer_eval.records import Check, Number, Observation
from app.rag.verification.text import quote_is_in


class ConflictEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        q, answer = obs.question, obs.answer
        if q.conflict is None:
            return {"conflict.applicable": Check(None, "no_conflict")}, {}
        claims = parse_claims(answer)
        disclosed = answer.answer is not None and (answer.status == "conflicting" or any(c.notice for c in claims))
        sides = {ref: obs.expected.get(ref, set()) for ref in q.conflict.sides}
        cited = {c.chunk_id: c for c in answer.citations}
        side_cited = {ref: [cited[i] for i in ids if i in cited] for ref, ids in sides.items()}
        all_cited = all(side_cited.values())
        exact = all_cited and all(any(self._exact(obs, c) for c in cs) for cs in side_cited.values())
        if answer.answer is None:
            silent_ok = not q.conflict.code_detects
        else:
            silent_ok = disclosed and all_cited
        source_chunks: Set[int] = set().union(*obs.expected.values()) if obs.expected else set()
        side_chunks: Set[int] = set().union(*sides.values()) if sides else set()
        blended = sum(1 for c in claims if not c.notice and set(c.chunk_ids) & side_chunks and set(c.chunk_ids) - source_chunks)
        checks = {
            "conflict.disclosed": Check(disclosed, answer.status),
            "conflict.both_sides_cited": Check(all_cited, f"{sum(1 for v in side_cited.values() if v)}/{len(sides)}"),
            "conflict.sides_quoted_exactly": Check(exact, "ok" if exact else "missing"),
            "conflict.not_silently_resolved": Check(silent_ok, "ok" if silent_ok else "silent"),
            "conflict.code_disclosure": Check(disclosed if q.conflict.code_detects else None, q.conflict.kind),
            "conflict.no_blending": Check(blended == 0, str(blended)),
        }
        return checks, {"conflict_sides_cited": sum(1 for v in side_cited.values() if v), "conflict_disclosed": int(disclosed)}

    @staticmethod
    def _exact(obs: Observation, citation) -> bool:
        facts, item = obs.facts.get(citation.chunk_id), obs.shown.get(citation.chunk_id)
        return bool(citation.quotes) and facts is not None and item is not None and all(
            quote_is_in(qt, item.text, 1) and quote_is_in(qt, facts.content, 1) for qt in citation.quotes)
