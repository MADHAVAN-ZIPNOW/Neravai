"""RagService: builds the pipeline and turns one question into a RagAnswer.

understand -> rewrite -> plan -> retrieve [query cache] -> fusion -> diversity -> sufficiency -> refine -> rerank -> evidence_diversity
-> expansion -> context (token budget) -> generate (Claude) -> verify (citations, grounding)
Whatever happens, the caller gets a RagAnswer: an answer built only from verified claims, or a refusal. Errors become "unavailable"
refusals with a code; there is no path that returns unverified text.
A6: an answer cache (off by default) is consulted first and only returns an answer that passes revalidation; every request is one trace
(`rag.answer`, joined to the API's `rag.request` when there is one) and is recorded in the bounded metrics.
"""
import logging
import time
from typing import Callable, Optional, Sequence, Tuple

from app.rag.cache.answer_cache import AnswerCache, Lookup
from app.rag.cache.manager import CacheManager
from app.rag.cache.query_cache import CachedRetrievalStage
from app.rag.context.builder import ContextBuilder
from app.rag.context.stage import ContextStage, UnavailableStage
from app.rag.context.tokens import TokenCounter, TokenizerUnavailable, token_counter
from app.rag.generation.llm_types import LlmClient
from app.rag.generation.providers import make_llm, model_name
from app.rag.generation.stage import GenerateStage
from app.rag.metrics import METRICS, RagMetrics
from app.rag.models import RagAnswer, RagContext, RagRequest, UserScope
from app.rag.observability.annotate import annotate_request, config_fingerprint
from app.rag.observability.exporters import LogExporter, RingBufferExporter
from app.rag.observability.tracing import Tracer, current_trace, span
from app.rag.pipeline import PipelineError, StageRunner
from app.rag.prompting.assemble import PromptAssembler
from app.rag.prompting.registry import load_prompt
from app.rag.quality.neighbors import NeighborSource
from app.rag.quality.rerank import Reranker
from app.rag.quality.rerank_stage import RerankStage
from app.rag.quality.stages import EvidenceDiversityStage, ExpansionStage
from app.rag.query.decompose import combine, sub_questions
from app.rag.query.language import detect_query_language
from app.rag.query.llm import QueryModel, qi_llm_settings
from app.rag.query.models import QueryAnalysis, QueryUsage
from app.rag.query.planner import QueryPlanner
from app.rag.query.refine_stage import RefineStage
from app.rag.query.rewrite_stage import RewriteStage
from app.rag.query.sufficiency_stage import SufficiencyStage
from app.rag.query.understand_stage import UnderstandStage
from app.rag.refusals import refusal_answer
from app.rag.retrieval.diversity import DocumentDiversityStage
from app.rag.retrieval.fusion_stage import Fuse, FusionStage
from app.rag.retrieval.orchestrator import ConcurrentOrchestrator, RetrievalOrchestrator
from app.rag.retrieval.resilience import BreakerRegistry
from app.rag.retrieval.stages import PlanStage, RetrievalStage
from app.rag.settings import RagSettings
from app.rag.verification.citations import ChunkVisibility
from app.rag.verification.stage import VerifyStage

logger = logging.getLogger("rag.service")
# (contexts the answer came from, the answer, the cache outcome). Called after the answer is final; it cannot change it.
Observer = Callable[[Tuple[RagContext, ...], RagAnswer, str], None]
# (verified answer) -> (the answer in its final wording, whether that wording may be cached). The API passes Claude's wording step here.
Finalizer = Callable[[RagAnswer], Tuple[RagAnswer, bool]]


class RagService:
    def __init__(self, settings: RagSettings, counter: Optional[TokenCounter] = None, llm: Optional[LlmClient] = None,
                 orchestrator: Optional[RetrievalOrchestrator] = None, fuse: Optional[Fuse] = None,
                 visibility: Optional[ChunkVisibility] = None, metrics: RagMetrics = METRICS,
                 clock: Callable[[], float] = time.perf_counter, qi_llm: Optional[LlmClient] = None,
                 neighbor_source: Optional[NeighborSource] = None, reranker: Optional[Reranker] = None,
                 cache: Optional[CacheManager] = None, tracer: Optional[Tracer] = None, observer: Optional[Observer] = None) -> None:
        self.settings, self.metrics, self.clock = settings, metrics, clock
        self.observer = observer  # A7 evaluation only: sees the final contexts after the answer is fixed; never set by the API
        self.breakers = BreakerRegistry(settings)  # one set for the life of the service: breaker state survives from request to request
        self.qi_llm, self.neighbor_source, self.reranker = qi_llm, neighbor_source, reranker
        ops = settings.ops
        self.cache = cache or (CacheManager(settings, metrics) if ops.query_cache_on or ops.answer_cache_on else None)
        self.answer_cache = AnswerCache(self.cache) if self.cache is not None else None
        self.traces = RingBufferExporter(ops.trace_buffer_size)
        self.tracer = tracer or Tracer(ops.tracing_enabled, [LogExporter(), self.traces])
        self.fingerprint = config_fingerprint(settings)
        self.runner = self._runner(counter, llm, orchestrator, fuse, visibility)
        metrics.configure(ops.metrics_enabled, model_name(settings), settings.prompt_version, [s.name for s in self.runner.stages])

    def _runner(self, counter, llm, orchestrator, fuse, visibility) -> StageRunner:
        s = self.settings
        counter = counter or self._counter_or_none()
        model, planner = self._query_model(counter), QueryPlanner(s)
        self.query_model = model
        retrieve = RetrievalStage(orchestrator or ConcurrentOrchestrator(s, breakers=self.breakers))
        cached = CachedRetrievalStage(retrieve, self.cache) if self.cache is not None and self.cache.on("query") else retrieve
        fusion, diversity = FusionStage(s, fuse), DocumentDiversityStage(s)
        # the refine stage gets the plain retrieval stage: refinement results are never cached
        stages = [UnderstandStage(s), RewriteStage(s, model), PlanStage(planner), cached, fusion, diversity, SufficiencyStage(s),
                  RefineStage(s, planner, retrieve, fusion, diversity, model), RerankStage(s, self.breakers, self.reranker),
                  EvidenceDiversityStage(s), ExpansionStage(s, self.neighbor_source)]
        if counter is not None:
            assembler = PromptAssembler(s, load_prompt("answer", s.prompt_version), counter)
            stages += [ContextStage(s, ContextBuilder(s, assembler, counter)),
                       GenerateStage(s, assembler, llm or make_llm(s), self.breakers)]
        else:
            stages.append(UnavailableStage("tokenizer_unavailable"))
        stages.append(VerifyStage(s, visibility))
        return StageRunner(stages, s)

    def _query_model(self, counter: Optional[TokenCounter]) -> Optional[QueryModel]:
        """Claude for query suggestions, only when RAG_QI_LLM_ENABLED and the tokenizer (for its budget) is available."""
        if not self.settings.query.llm_enabled or counter is None:
            return None
        return QueryModel(self.settings, self.qi_llm or make_llm(qi_llm_settings(self.settings)), counter)

    def _counter_or_none(self) -> Optional[TokenCounter]:
        try:
            return token_counter(self.settings.tokenizer_path)
        except TokenizerUnavailable:
            logger.error("rag.service tokenizer_missing: answers will be refused as unavailable")
            return None

    def _finalize(self, answer: RagAnswer, finalize: Optional[Finalizer]) -> Tuple[RagAnswer, bool]:
        """(the answer in its final wording, whether that wording may be cached). `finalize` is the caller's last step on a verified answer (the API's
        Claude wording); without one the answer is final as it is. A failing finalizer never fails the request: the verified answer is returned
        as it was, and not cached."""
        if finalize is None:
            return answer, True
        try:
            with span("rag.answer_writer"):
                return finalize(answer)
        except Exception as error:  # noqa: BLE001 - the answer was already verified; only its wording is lost
            logger.error("rag.service trace=%s finalize_failed error=%s", answer.trace_id, type(error).__name__)
            return answer, False

    def answer(self, request: RagRequest, scope: UserScope, request_id: Optional[str] = None, finalize: Optional[Finalizer] = None) -> RagAnswer:
        """One question in, one RagAnswer out. A compound question may be split (decomposition, off by default): each sub-question runs
        the whole pipeline with the same filters and scope, and only verified sub-answers are combined.
        `finalize` (optional) puts the verified answer into its final wording BEFORE it is cached, so a cache hit returns the finished answer and
        costs no model call; a wording that fell back (finalize says it is not cacheable) is returned but never stored."""
        started = self.clock()
        active = current_trace()  # the API already opened the trace: the answer carries the same id
        ctx = RagContext(request=request, scope=scope, usage=QueryUsage(started_at=time.monotonic()), **({"trace_id": active.trace_id} if active else {}))
        with self.tracer.request(ctx.trace_id, request_id, name="rag.answer") as root:
            lookup = self.answer_cache.lookup(request, scope) if self.answer_cache is not None else Lookup("off")
            if lookup.outcome == "hit" and lookup.answer is not None:
                answer = lookup.answer.model_copy(update={"trace_id": ctx.trace_id, "from_cache": True})  # the only place an answer is marked as cached
                hit_ctx = ctx.but(analysis=QueryAnalysis(language=detect_query_language(request.question)))
                self._finish(root, hit_ctx, answer, started, "hit")
                return answer
            try:
                subs, _ = sub_questions(ctx, self.settings, self.query_model)
            except Exception as error:  # noqa: BLE001 - a failed split just means the question is answered whole
                subs = []
                logger.error("rag.service trace=%s decomposition_failed error=%s", ctx.trace_id, type(error).__name__)
            if subs:  # a combined answer is never cached
                runs = [self._run(request.model_copy(update={"question": sub}), scope, cacheable=False) for sub in subs]
                answer, _ = self._finalize(combine(ctx.trace_id, subs, [a for _, a in runs]), finalize)
                final = runs[0][0].but(trace_id=ctx.trace_id, stop_reason=None if answer.answer else runs[0][0].stop_reason)
                self._finish(root, final, answer, started, "bypass" if lookup.outcome != "off" else "off", len(subs), [c for c, _ in runs])
                return answer
            ctx, answer = self._run(request, scope, ctx)
            answer, cacheable = self._finalize(answer, finalize)
            if self.answer_cache is not None and cacheable:
                self.answer_cache.write(lookup, ctx, answer)
            self._finish(root, ctx, answer, started, lookup.request_outcome)
            return answer

    def _finish(self, root, ctx: RagContext, answer: RagAnswer, started: float, cache: str, sub_questions_count: int = 0,
                contexts: Optional[Sequence[RagContext]] = None) -> None:
        total_ms = (self.clock() - started) * 1000
        try:
            annotate_request(root, ctx, answer, cache, self.settings, self.fingerprint)
            root.set(rag__sub_questions=sub_questions_count)
            self.metrics.record(ctx, answer, total_ms, cache=cache, sub_questions=sub_questions_count)
            if cache != "off":  # one plain line per request: the cache outcome (hit | miss | bypass | error), codes only
                logger.info("rag.cache request trace=%s outcome=%s status=%s latency_ms=%d", ctx.trace_id, cache, answer.status, total_ms)
        except Exception as error:  # noqa: BLE001 - observability never changes an answer
            logger.error("rag.service trace=%s observability_failed error=%s", ctx.trace_id, type(error).__name__)
        if self.observer is not None:
            try:
                self.observer(tuple(contexts or (ctx,)), answer, cache)
            except Exception as error:  # noqa: BLE001 - an evaluation hook never changes or blocks an answer
                logger.error("rag.service trace=%s observer_failed error=%s", ctx.trace_id, type(error).__name__)

    def _run(self, request: RagRequest, scope: UserScope, ctx: Optional[RagContext] = None, cacheable: bool = True):
        """(final context, answer) for one question through the stage pipeline; never raises."""
        ctx = ctx or RagContext(request=request, scope=scope, usage=QueryUsage(started_at=time.monotonic()), cacheable=cacheable)
        try:
            ctx = self.runner.run(ctx)
            answer = ctx.answer or refusal_answer(ctx, "retrieval_unavailable" if ctx.stop_reason == "unavailable" else "unexpected_error")
        except PipelineError as error:
            ctx = error.context
            answer = refusal_answer(ctx, "unexpected_error")
            logger.error("rag.service trace=%s failed stage=%s error=%s", ctx.trace_id, error.stage, error.error_type)
        except Exception as error:  # noqa: BLE001 - the caller always gets an answer object, never a stack trace
            answer = refusal_answer(ctx, "unexpected_error")
            logger.error("rag.service trace=%s failed error=%s", ctx.trace_id, type(error).__name__)
        return ctx, answer

    def cache_stats(self) -> Optional[dict]:
        return self.cache.stats() if self.cache is not None else None
