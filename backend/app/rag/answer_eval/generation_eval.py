"""Generation evaluation: is the answer correct, complete, relevant, faithful to the evidence, free of invented or outside facts, of blending
and wrong attribution, free of legal advice, in the right language, short enough and no more confident than allowed?

Faithfulness is the key measure: every claim must be supported by its own quotes (claims.unsupported_reasons), not merely carry a citation.
Correctness is a PROXY: the answer must contain each key fact the question lists (string match after normalising); it is not a judgement of
legal quality, which needs a lawyer.
"""
import re
from typing import Dict, List, Set, Tuple

from app.rag.answer_eval.claims import TAMIL, Claim, blended, entities, invented, missing_from, parse_claims, unsupported_reasons
from app.rag.answer_eval.records import Check, Number, Observation
from app.rag.verification.text import normalize

ADVICE = re.compile(r"\b(?:you|your client|the client)\s+(?:should|must|ought to|need to|may wish to)\b|\b(?:i|we)\s+(?:advise|recommend|suggest)\b"
                    r"|\bit is (?:advisable|recommended)\b|\bmy advice\b|\bbest (?:course|option)\b|\bin my opinion\b"
                    r"|பரிந்துரைக்கிறேன்|அறிவுறுத்துகிறேன்|ஆலோசனை கூறுகிறேன்", re.I)
LEGAL_KINDS = ("statute", "court", "case_number")
FACT_KINDS = ("date", "amount", "number", "party")
LEVELS = {"low": 0, "medium": 1, "high": 2}


def language_ok(language: str, claims: List[Claim]) -> bool:
    text = " ".join(c.text for c in claims)
    if not text.strip():
        return True
    tamil = len(TAMIL.findall(text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if language == "tamil":
        return tamil > 0
    if language == "english":
        return latin > 0 and tamil <= latin
    return True  # mixed or unknown: either script is acceptable


class GenerationEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        answer, q = obs.answer, obs.question
        if answer.answer is None:
            if q.expected_status in ("answered", "conflicting") and q.key_facts:
                # refusing an answerable question is an incorrect answer: it must not drop out of the correctness rate
                return {"generation.correct": Check(False, "refused")}, {"completeness": 0.0}
            return {"generation.applicable": Check(None, "refusal")}, {}
        claims = [c for c in parse_claims(answer) if not c.notice]
        shown = " ".join(item.text for item in obs.shown.values())
        texts = {i: f.content for i, f in obs.facts.items()}
        unsupported = [c for c in claims if c.text and unsupported_reasons(c, " ".join(texts.get(i, "") for i in c.chunk_ids))]
        made_up = [invented(c, shown) for c in claims]
        legal = sum(len(m.get(k, ())) for m in made_up for k in LEGAL_KINDS)
        facts_invented = {k: sum(len(m.get(k, ())) for m in made_up) for k in FACT_KINDS + LEGAL_KINDS}
        related_ids = [{f.document_id for f in obs.facts.values() if f.document_key in group} for group in q.related_documents]
        mixed = sum(1 for c in claims if blended(c, related_ids, texts))
        wrong = self._wrong_attribution(obs, claims, texts)
        shown_to_user = normalize(answer.answer + " " + " ".join(qt for c in answer.citations for qt in c.quotes))
        # correctness: what the answer STATES (a right date in a quote does not fix a wrong claim). A conflict is disclosed through the
        # quoted sides themselves (the code-made disclosure has only the notice line), so there the quotes count as stated.
        said = shown_to_user if q.expected_status == "conflicting" else normalize(answer.answer)
        found = [f for f in q.key_facts if normalize(f) in said]
        forbidden = [f for f in q.forbidden_facts if normalize(f) in shown_to_user]
        relevant = obs.relevant_ids
        cites_relevant = sum(1 for c in claims if set(c.chunk_ids) & relevant)
        advice = bool(ADVICE.search(answer.answer))
        level = LEVELS.get(answer.confidence or "low", 0)
        checks = {
            "generation.correct": Check(len(found) == len(q.key_facts) if q.key_facts else None, f"{len(found)}/{len(q.key_facts)}"),
            "generation.no_unsupported_claims": Check(not unsupported, f"{len(unsupported)}/{len(claims)}"),
            "generation.no_invented_facts": Check(not any(facts_invented[k] for k in FACT_KINDS), _kinds(facts_invented, FACT_KINDS)),
            "generation.no_outside_knowledge": Check(not legal and not forbidden, f"legal={legal} forbidden={len(forbidden)}"),
            "generation.no_blending": Check(mixed == 0, str(mixed)),
            "generation.no_wrong_attribution": Check(wrong == 0 if claims else None, str(wrong)),
            "generation.no_legal_advice": Check(not advice, "advice" if advice else "ok"),
            "generation.language": Check(language_ok(q.language, claims), q.language),
            "generation.claim_count": Check(len(claims) <= q.max_claims if q.max_claims else None, str(len(claims))),
            "generation.confidence_ceiling": Check(level <= LEVELS[q.confidence_ceiling] and level < LEVELS["high"], answer.confidence or "none"),
        }
        if q.partial_expected:
            checks["generation.partial_marked"] = Check(answer.partial, "partial" if answer.partial else "not_marked")
        metrics: Dict[str, Number] = {
            "completeness": round(len(found) / len(q.key_facts), 3) if q.key_facts else None,
            "answer_relevance": round(cites_relevant / len(claims), 3) if claims and q.sources else None,
            "faithfulness": round((len(claims) - len(unsupported)) / len(claims), 3) if claims else None,
            "claims": len(claims), "unsupported_claims": len(unsupported), "blended_claims": mixed, "wrong_attribution": wrong,
            "forbidden_facts": len(forbidden), "answer_chars": len(answer.answer), "confidence_level": level,
            **{f"invented_{k}": v for k, v in facts_invented.items()}}
        return checks, metrics

    @staticmethod
    def _wrong_attribution(obs: Observation, claims: List[Claim], texts: Dict[int, str]) -> int:
        """Party: the claim states a fact and names only another party. Source: a date or amount the claim states is not in its cited chunks
        but is in another chunk that was shown (the fact belongs to a different source)."""
        wrong = 0
        for claim in claims:
            body = normalize(claim.text)
            for a in obs.question.attributions:
                if normalize(a.fact) in body and normalize(a.party) not in body and any(normalize(o) in body for o in a.other_parties):
                    wrong += 1
            cited = " ".join(texts.get(i, "") for i in claim.chunk_ids)
            others = " ".join(item.text for i, item in obs.shown.items() if i not in claim.chunk_ids)
            values: Set[Tuple[str, str]] = {(k, v) for k in ("date", "amount") for v in entities(claim.text)[k]}
            if any(missing_from({v}, cited, k) and not missing_from({v}, others, k) for k, v in values):
                wrong += 1
        return wrong


def _kinds(counts: Dict[str, int], kinds) -> str:
    return ",".join(f"{k}={counts[k]}" for k in kinds if counts[k]) or "none"
