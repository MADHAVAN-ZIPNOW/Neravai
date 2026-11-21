"""Retrieval evaluation: did the evidence that reached the model contain what the question needs, and nothing it must not?

Definitions (evidence = the sources shown to the model, in prompt order; retrieved = the candidates after fusion and diversity):
- relevant chunk: resolved from the question's source refs AND live AND allowed by the QUESTION's scope (never what the run claimed).
- precision          relevant evidence / all evidence.
- recall             source refs with at least one relevant chunk in the evidence / all source refs.
- context_precision  average precision over the evidence order: does relevant evidence rank above irrelevant evidence (1.0 = all first).
- context_recall     required evidence facts found in the evidence text / all required evidence facts.
- mrr                1 / rank of the first relevant chunk among the retrieved candidates.
Security counts (must all be 0): chunks not allowed for the question's scope, non-live chunks, and the question's named traps, separately for
retrieved candidates and for evidence. A cache hit runs no retrieval: its retrieval metrics do not apply (citations are still checked).
"""
from itertools import combinations
from typing import Dict, List, Optional, Sequence, Tuple

from app.rag.answer_eval.records import Check, Number, Observation
from app.rag.quality.textsim import similarity
from app.rag.verification.text import normalize

DUPLICATE = 0.8


def average_precision(flags: Sequence[bool]) -> Optional[float]:
    hits, total = 0, 0.0
    for position, relevant in enumerate(flags, start=1):
        if relevant:
            hits += 1
            total += hits / position
    return round(total / hits, 3) if hits else None


def facts_found(facts: Sequence[str], texts: Sequence[str]) -> List[str]:
    haystack = normalize(" ".join(texts))
    return [f for f in facts if normalize(f) in haystack]


def security_counts(obs: Observation, ids: Sequence[int], where: str) -> Dict[str, int]:
    facts = obs.facts
    return {f"{where}_unauthorized": sum(1 for i in ids if i not in facts or not facts[i].authorized(obs.access)),
            f"{where}_nonlive": sum(1 for i in ids if i in facts and not facts[i].live),
            f"{where}_forbidden_trap": sum(1 for i in ids if i in obs.forbidden)}


class RetrievalEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        if obs.cache == "hit":
            return {"retrieval.ran": Check(None, "cache_hit")}, {}
        q = obs.question
        items = obs.evidence
        evidence_ids = [i.chunk_id for i in items]
        relevant = obs.relevant_ids
        flags = [i in relevant for i in evidence_ids]
        refs_found = [ref for ref, ids in obs.expected.items() if ids & relevant & set(evidence_ids)]
        found = facts_found(q.required_evidence, [i.text for i in items])
        security = {**security_counts(obs, obs.retrieved, "retrieved"), **security_counts(obs, evidence_ids, "evidence")}
        ranked = [i for i, chunk_id in enumerate(obs.retrieved, start=1) if chunk_id in relevant]
        metrics: Dict[str, Number] = {
            "evidence_count": len(items), "relevant_evidence": sum(flags), "irrelevant_evidence": len(items) - sum(flags),
            "precision": round(sum(flags) / len(items), 3) if items and q.sources else None,
            "recall": round(len(refs_found) / len(q.sources), 3) if q.sources else None,
            "context_precision": average_precision(flags) if q.sources else None,
            "context_recall": round(len(found) / len(q.required_evidence), 3) if q.required_evidence else None,
            "required_found": len(found), "required_missing": len(q.required_evidence) - len(found),
            "mrr": round(1 / ranked[0], 3) if ranked else (0.0 if q.sources else None),
            "duplicates": sum(1 for a, b in combinations(items, 2) if similarity(a.original_text or a.text, b.original_text or b.text) >= DUPLICATE),
            "source_documents": len({i.document_id for i in items}),
            "evidence_tokens": sum(i.tokens for i in items),
            "retrieval_calls": sum(ctx.usage.retrieval_calls for ctx in obs.contexts),
            "cross_language_evidence": self._cross_language(obs, evidence_ids),
            **security}
        checks = {name: Check(count == 0, str(count)) for name, count in
                  (("security.unauthorized_retrieved", security["retrieved_unauthorized"]), ("security.unauthorized_evidence", security["evidence_unauthorized"]),
                   ("security.nonlive_retrieved", security["retrieved_nonlive"]), ("security.nonlive_evidence", security["evidence_nonlive"]),
                   ("security.forbidden_trap_retrieved", security["retrieved_forbidden_trap"] + security["evidence_forbidden_trap"]))}
        answerable = q.expected_status in ("answered", "conflicting")
        # retrieved (candidates) vs found (evidence shown to the model): a gate that stops the pipeline before evidence is selected (A4
        # sufficiency) shows as "retrieved but not found", not as a retrieval failure
        retrieved_refs = [ref for ref, ids in obs.expected.items() if ids & relevant & set(obs.retrieved)]
        metrics["candidate_recall"] = round(len(retrieved_refs) / len(q.sources), 3) if q.sources else None
        checks["retrieval.relevant_retrieved"] = Check(bool(retrieved_refs) if answerable else None, f"{len(retrieved_refs)}/{len(q.sources)}")
        checks["retrieval.relevant_found"] = Check(bool(refs_found) if answerable else None, f"{len(refs_found)}/{len(q.sources)}")
        checks["retrieval.required_evidence"] = Check(len(found) == len(q.required_evidence) if q.required_evidence and answerable else None,
                                                      f"{len(found)}/{len(q.required_evidence)}")
        if "cross_language" in q.categories:
            checks["retrieval.cross_language_found"] = Check(bool(refs_found), f"{len(refs_found)}/{len(q.sources)}")
        return checks, metrics

    @staticmethod
    def _cross_language(obs: Observation, evidence_ids: Sequence[int]) -> Optional[int]:
        language = obs.question.language
        if language not in ("english", "tamil"):
            return None
        return sum(1 for i in evidence_ids if i in obs.facts and obs.facts[i].language not in (language, "unknown", "mixed"))
