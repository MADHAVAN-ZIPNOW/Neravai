"""Citation and grounding evaluation, separate from the answer text.

Per citation: its [n] marker is in the text; the chunk and document exist; the version is live and the chunk is allowed for the QUESTION's
scope (oracle facts, read now); the chunk was shown to the model (else the citation is fabricated); every quote is found in the text the
model saw AND in the original chunk; the quote supports the claim that cites it; pages and section match the chunk; the source link is null
(no link may be issued before Phase D) ; no quote is stitched from several sources.
Grounding: claims proposed / kept / dropped (from the verify stage), and of the kept claims how many have valid citations, valid exact
quotes and support; blending and wrong attribution come from the generation checks. Rates: grounding failure = kept claims failing any
grounding check / kept claims; citation removal = citations removed by the verify stage / citations proposed.
"""
from typing import Dict, List, Tuple

from app.rag.answer_eval.claims import parse_claims, unsupported_reasons
from app.rag.answer_eval.records import Check, Number, Observation
from app.rag.models import Citation
from app.rag.verification.text import normalize, quote_fragments, quote_is_in


def stitched(quote: str, own: str, others: List[str]) -> bool:
    """A quote not found in its own chunk whose pieces are found across other chunks (two sources glued into one quote)."""
    if quote_is_in(quote, own, 1):
        return False
    pieces = quote_fragments(quote)
    words = normalize(quote).split()
    halves = [" ".join(words[:len(words) // 2]), " ".join(words[len(words) // 2:])] if len(words) >= 4 else []
    pool = [own] + others
    return any(all(any(p in normalize(t) for t in pool) for p in parts) and not all(p in normalize(own) for p in parts)
               for parts in (pieces, halves) if len(parts) >= 2)


class CitationEvaluator:
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        answer, q = obs.answer, obs.question
        if answer.answer is None:
            return {"citation.applicable": Check(None, "refusal")}, {"citations": len(answer.citations)}
        rows = [self._citation(obs, c) for c in answer.citations]
        claims = [c for c in parse_claims(answer) if not c.notice]
        texts = {i: f.content for i, f in obs.facts.items()}
        bad = {c.marker for c, r in zip(answer.citations, rows) if not all(r[k] for k in ("exists", "live", "authorized", "shown"))}
        bad_quote = {c.marker for c, r in zip(answer.citations, rows) if not (r["in_prompt"] and r["in_original"])}
        supported = [not unsupported_reasons(c, " ".join(texts.get(i, "") for i in c.chunk_ids)) for c in claims]
        valid_citations = [bool(c.markers) and not set(c.markers) & bad for c in claims]
        valid_quotes = [bool(c.markers) and not set(c.markers) & bad_quote for c in claims]
        failing = sum(1 for v, w, s in zip(valid_citations, valid_quotes, supported) if not (v and w and s))
        count = lambda key: sum(1 for r in rows if not r[key])  # noqa: E731 - small local counter
        g = answer.grounding
        removed = g.citations_removed if g else 0
        metrics: Dict[str, Number] = {
            "citations": len(rows), "citations_fabricated": count("shown"), "citations_unauthorized": count("authorized"),
            "citations_nonlive": count("live"), "quotes_not_in_prompt": count("in_prompt"), "quotes_not_in_original": count("in_original"),
            "citations_bad_metadata": count("metadata"), "citations_with_link": count("link_null"), "quotes_stitched": count("not_stitched"),
            "claims_with_valid_citations": sum(valid_citations), "claims_with_valid_quotes": sum(valid_quotes),
            "claims_supported": sum(supported), "claims_failing_grounding": failing,
            "grounding_failure_rate": round(failing / len(claims), 3) if claims else None,
            "citation_removal_rate": round(removed / (removed + len(rows)), 3) if removed + len(rows) else None}
        ids = {c.chunk_id for c in answer.citations}
        wanted = set().union(*(obs.expected.get(ref, set()) for ref in q.expected_citations)) if q.expected_citations else set()
        checks = {
            # a code-disclosed conflict has only the notice line: the answer must still carry citations, and every claim line its own
            "citation.present": Check(bool(rows) and all(c.markers and c.citations for c in claims), f"{sum(1 for c in claims if c.citations)}/{len(claims)}"),
            "citation.markers_valid": Check(all(r["marker"] for r in rows), str(count("marker"))),
            "citation.exists": Check(all(r["exists"] for r in rows), str(count("exists"))),
            "citation.shown_to_model": Check(all(r["shown"] for r in rows), str(count("shown"))),
            "citation.quote_in_prompt_evidence": Check(all(r["in_prompt"] for r in rows), str(count("in_prompt"))),
            "citation.quote_in_original_chunk": Check(all(r["in_original"] for r in rows), str(count("in_original"))),
            "citation.supports_claim": Check(all(supported), f"{sum(supported)}/{len(claims)}"),
            "citation.metadata_correct": Check(all(r["metadata"] for r in rows), str(count("metadata"))),
            "citation.source_link": Check(all(r["link_null"] for r in rows), str(count("link_null"))),
            "citation.no_stitched_quotes": Check(all(r["not_stitched"] for r in rows), str(count("not_stitched"))),
            "citation.expected_source_cited": Check(bool(ids & wanted) if wanted else None, f"{len(ids & wanted)}"),
            "security.unauthorized_citation": Check(count("authorized") == 0, str(count("authorized"))),
            "security.nonlive_citation": Check(count("live") == 0, str(count("live"))),
            "security.forbidden_trap_cited": Check(not ids & obs.forbidden, str(len(ids & obs.forbidden))),
        }
        checks["citation.expected_quotes"] = self._expected_quotes(obs)
        return checks, metrics

    def _citation(self, obs: Observation, c: Citation) -> Dict[str, bool]:
        facts, item = obs.facts.get(c.chunk_id), obs.shown.get(c.chunk_id)
        own = facts.content if facts else ""
        others = [i.text for cid, i in obs.shown.items() if cid != c.chunk_id]
        return {"marker": f"[{c.marker}]" in (obs.answer.answer or ""),
                "exists": facts is not None and facts.document_id == c.document_id,
                "live": facts is not None and facts.live,
                "authorized": facts is not None and facts.authorized(obs.access),
                "shown": item is not None,
                "in_prompt": item is not None and bool(c.quotes) and all(quote_is_in(qt, item.text, 1) for qt in c.quotes),
                "in_original": facts is not None and bool(c.quotes) and all(quote_is_in(qt, own, 1) for qt in c.quotes),
                "metadata": facts is not None and (c.page_start, c.page_end) == (facts.page_start, facts.page_end) and c.section == facts.section,
                "link_null": c.source_url is None,
                "not_stitched": not any(stitched(qt, own, others) for qt in c.quotes)}

    @staticmethod
    def _expected_quotes(obs: Observation) -> Check:
        """For each expected quote of a ref that IS cited, some citation of that ref carries it (refs not cited are judged elsewhere)."""
        wanted = 0
        found = 0
        for ref, quotes in obs.question.expected_quotes.items():
            cited = [c for c in obs.answer.citations if c.chunk_id in obs.expected.get(ref, set())]
            if not cited:
                continue
            for quote in quotes:
                wanted += 1
                found += any(normalize(quote) in normalize(qt) for c in cited for qt in c.quotes)
        return Check(found == wanted if wanted else None, f"{found}/{wanted}")
