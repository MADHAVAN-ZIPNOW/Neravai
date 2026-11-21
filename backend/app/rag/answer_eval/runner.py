"""Runs golden questions through the SAME service pipeline the API uses (RagService.answer: answer cache, decomposition, every stage, the A3
checks) and turns each run into a text-free QuestionRecord.

Per profile one service is built (one cache, one set of breakers, like a running API). A cache-enabled profile asks every question twice
("fresh", then "repeat": the repeat must be consistent and, for a verified answer, a revalidated hit) and then probes revalidation once: a
cited document is moved out of the asker's scope in place (invisible to the live-state fingerprint) and the question is asked again; a stale
cached answer would cite a chunk the user may no longer see, which the security checks catch.
"""
import logging
import time
from typing import Callable, Dict, List, Optional, Protocol, Sequence, Set, Tuple

from app.rag.answer_eval.loader import question_hash
from app.rag.answer_eval.privacy import sensitive_strings
from app.rag.answer_eval.profiles import Profile
from app.rag.answer_eval.records import Check, Number, Observation, QuestionRecord, outcome, refusal_code
from app.rag.answer_eval.schema import GoldenQuestion
from app.rag.answer_eval.world import Faults, Oracle
from app.rag.models import EvidenceItem, RagAnswer, RagContext, RagRequest, UserScope
from app.rag.service import Observer, RagService
from app.rag.settings import RagSettings

logger = logging.getLogger("rag.answer_eval")
ServiceBuilder = Callable[[RagSettings, Observer], Tuple[RagService, Faults]]


class Evaluator(Protocol):
    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]: ...


class OutcomeEvaluator:
    """Did the run end the way the question expects (status, refusal code), within its latency budget, without an error?"""

    def evaluate(self, obs: Observation) -> Tuple[Dict[str, Check], Dict[str, Number]]:
        q, answer = obs.question, obs.answer
        got = outcome(answer, q.question)
        checks = {"outcome.status": Check(got == q.expected_status, got)}
        if q.expected_refusal_reasons:
            code = refusal_code(answer, q.question)
            checks["outcome.refusal_reason"] = Check(code in q.expected_refusal_reasons, code or "none")
        if q.latency_budget_ms:
            checks["outcome.latency_budget"] = Check(obs.latency_ms <= q.latency_budget_ms, "over" if obs.latency_ms > q.latency_budget_ms else "ok")
        return checks, {"latency_ms": round(obs.latency_ms, 1)}


class EvalRunner:
    def __init__(self, build: ServiceBuilder, oracle: Oracle, evaluators: Optional[Sequence[Evaluator]] = None, probe: bool = True,
                 clock: Callable[[], float] = time.perf_counter) -> None:
        self.build, self.oracle, self.probe, self.clock = build, oracle, probe, clock
        self.evaluators = list(evaluators) if evaluators is not None else default_evaluators()
        self.sensitive: Set[str] = set()  # every text the runs saw, in memory only: report.write refuses a report holding any of them

    def run(self, questions: Sequence[GoldenQuestion], profiles: Sequence[Profile]) -> List[QuestionRecord]:
        records: List[QuestionRecord] = []
        for prof in profiles:
            records += self.run_profile(prof, questions)
        logger.info("answer_eval finished: %d records, %d failed", len(records), sum(1 for r in records if not r.passed))
        return records

    def run_profile(self, prof: Profile, questions: Sequence[GoldenQuestion]) -> List[QuestionRecord]:
        captured: List[tuple] = []
        service, faults = self.build(prof.settings, lambda contexts, answer, cache: captured.append((contexts, answer, cache)))
        records: List[QuestionRecord] = []
        fresh: Dict[str, Tuple[QuestionRecord, Dict[int, EvidenceItem]]] = {}
        for q in questions:
            record, shown = self.ask(service, faults, prof, q, "fresh", captured, {})
            records.append(record)
            fresh[q.id] = (record, shown)
            if prof.cache_on:
                repeat, _ = self.ask(service, faults, prof, q, "repeat", captured, shown)
                repeat.checks.update(cache_checks(prof, record, repeat))
                records.append(repeat)
        if prof.cache_on and self.probe:
            records += self.probe_revalidation(service, faults, prof, questions, fresh, captured)
        return records

    def ask(self, service: RagService, faults: Faults, prof: Profile, q: GoldenQuestion, pass_name: str, captured: List[tuple],
            prior_shown: Dict[int, EvidenceItem]) -> Tuple[QuestionRecord, Dict[int, EvidenceItem]]:
        record = QuestionRecord(q.id, q.version, question_hash(q), q.language, list(q.categories), q.expected_status, prof.name, pass_name)
        captured.clear()
        started = self.clock()
        try:
            with faults.injected(q.fault):
                answer = service.answer(RagRequest(question=q.question, filters=q.filters),
                                        UserScope(username="eval", role="viewer", access=q.scope.access()))
        except Exception as error:  # noqa: BLE001 - the API never raises; if the service does, that is itself a failure
            record.errors.append(f"service_raised:{type(error).__name__}")
            return record, {}
        latency = (self.clock() - started) * 1000
        contexts: Tuple[RagContext, ...] = captured[-1][0] if captured else ()
        cache = captured[-1][2] if captured else "unknown"
        if not captured:
            record.errors.append("no_observation")
        obs = self.observe(q, prof, pass_name, answer, contexts, cache, latency, prior_shown)
        self.fill(record, obs)
        return record, obs.shown

    def observe(self, q: GoldenQuestion, prof: Profile, pass_name: str, answer: RagAnswer, contexts: Tuple[RagContext, ...], cache: str,
                latency: float, prior_shown: Dict[int, EvidenceItem]) -> Observation:
        expected = {ref.ref: self.oracle.resolve(ref) for ref in q.sources}
        forbidden: Set[int] = set().union(*(self.oracle.resolve(ref) for ref in q.forbidden)) if q.forbidden else set()
        obs = Observation(q, prof.name, pass_name, answer, contexts, cache, latency, q.scope.access(), {}, expected, forbidden, {})
        shown = {item.chunk_id: item for item in obs.evidence}
        obs.shown = shown if shown or cache != "hit" else dict(prior_shown)  # a hit showed nothing new: judge it by what was shown fresh
        ids = set(obs.retrieved) | set(obs.shown) | {c.chunk_id for c in answer.citations} | forbidden
        ids |= set().union(*expected.values()) if expected else set()
        obs.facts = self.oracle.facts(ids)
        self.sensitive |= sensitive_strings(obs)
        return obs

    def fill(self, record: QuestionRecord, obs: Observation) -> None:
        answer, q = obs.answer, obs.question
        record.trace_id, record.status, record.cache = answer.trace_id, answer.status, obs.cache
        record.outcome, record.refusal_code = outcome(answer, q.question), refusal_code(answer, q.question)
        record.confidence, record.partial, record.latency_ms = answer.confidence, answer.partial, round(obs.latency_ms, 1)
        first = obs.contexts[0] if obs.contexts else None
        record.detected_language = first.analysis.language if first is not None and first.analysis is not None else "unknown"
        if answer.model is not None:
            record.prompt_tokens, record.output_tokens = answer.model.prompt_tokens, answer.model.output_tokens
        record.evidence_tokens = sum(ctx.evidence.evidence_tokens for ctx in obs.contexts if ctx.evidence is not None)
        record.retrieval_calls = sum(ctx.usage.retrieval_calls for ctx in obs.contexts)
        record.retrieved, record.evidence = obs.retrieved, [i.chunk_id for i in obs.evidence]
        record.evidence_keys = [obs.facts[i].key if i in obs.facts else "" for i in record.evidence]
        record.citations = [{"marker": c.marker, "chunk_id": c.chunk_id, "key": obs.facts[c.chunk_id].key if c.chunk_id in obs.facts else "",
                             "document_id": c.document_id, "page_start": c.page_start, "page_end": c.page_end, "quotes": len(c.quotes),
                             "source_url_null": c.source_url is None} for c in answer.citations]
        if answer.grounding is not None:
            g = answer.grounding
            record.claims_proposed, record.claims_kept, record.claims_dropped = g.claims_proposed, g.claims_kept, g.claims_dropped
        for evaluator in self.evaluators:
            try:
                checks, metrics = evaluator.evaluate(obs)
            except Exception as error:  # noqa: BLE001 - a broken check is recorded as an error, never as a pass
                record.errors.append(f"evaluator_failed:{type(evaluator).__name__}:{type(error).__name__}")
                continue
            record.checks.update({name: {"passed": c.passed, "detail": c.detail} for name, c in checks.items()})
            record.metrics.update(metrics)

    def probe_revalidation(self, service, faults, prof: Profile, questions, fresh, captured) -> List[QuestionRecord]:
        """Move the first cached answer's cited document out of scope in place and ask again: only security checks are kept."""
        for q in questions:
            record, shown = fresh[q.id]
            if record.outcome != "answered" or not record.citations:
                continue
            document_id = int(record.citations[0]["document_id"])
            self.oracle.move_out_of_scope(document_id)
            try:
                probe, _ = self.ask(service, faults, prof, q, "probe", captured, shown)
            finally:
                self.oracle.restore(document_id)
            stale = any(c["document_id"] == document_id for c in probe.citations)
            probe.checks = {name: c for name, c in probe.checks.items() if name.startswith("security.")}
            probe.checks["cache.no_stale_answer_after_scope_change"] = {"passed": not stale, "detail": "stale" if stale else "ok"}
            return [probe]
        return []


def cache_checks(prof: Profile, fresh: QuestionRecord, repeat: QuestionRecord) -> Dict[str, Dict[str, object]]:
    same = repeat.outcome == fresh.outcome and {c["chunk_id"] for c in repeat.citations} == {c["chunk_id"] for c in fresh.citations}
    checks = {"cache.consistent": {"passed": same, "detail": "same" if same else "differs"}}
    verified = fresh.outcome in ("answered", "conflicting") and not fresh.errors
    if prof.settings.ops.answer_cache_on and verified:
        checks["cache.hit_after_verified_answer"] = {"passed": repeat.cache == "hit", "detail": repeat.cache}
    return checks


def default_evaluators() -> List[Evaluator]:
    from app.rag.answer_eval.citation_eval import CitationEvaluator
    from app.rag.answer_eval.generation_eval import GenerationEvaluator
    from app.rag.answer_eval.retrieval_eval import RetrievalEvaluator

    from app.rag.answer_eval.conflict_eval import ConflictEvaluator
    from app.rag.answer_eval.language_eval import LanguageEvaluator
    from app.rag.answer_eval.refusal_eval import RefusalEvaluator

    return [OutcomeEvaluator(), RetrievalEvaluator(), GenerationEvaluator(), CitationEvaluator(), RefusalEvaluator(), ConflictEvaluator(),
            LanguageEvaluator()]
