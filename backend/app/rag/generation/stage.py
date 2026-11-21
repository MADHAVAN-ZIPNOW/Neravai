"""Generate stage: builds the prompt, calls the local model with the JSON schema, parses the reply. It decides nothing about truth:
verification (the next stage) checks every claim and citation in code. Any failure here ends the pipeline with a refusal, never an answer."""
import threading
import time
from typing import Optional

from pydantic import ValidationError

from app.rag.generation.ollama_llm import LlmBadReply, LlmClient, LlmError
from app.rag.generation.providers import is_claude, model_name
from app.rag.generation.schema import answer_schema
from app.rag.models import Generation, ModelOutput, RagContext
from app.rag.observability.tracing import span, status_for_error
from app.rag.prompting.assemble import PromptAssembler
from app.rag.refusals import refuse
from app.rag.retrieval.resilience import BreakerRegistry
from app.rag.settings import RagSettings


class LlmGate:
    """At most `limit` questions use the model at once (one GPU); the others wait up to `wait_s`."""

    def __init__(self, limit: int, wait_s: float) -> None:
        self._semaphore, self.wait_s = threading.BoundedSemaphore(limit), wait_s

    def acquire(self) -> bool:
        return self._semaphore.acquire(timeout=self.wait_s)

    def release(self) -> None:
        self._semaphore.release()


class GenerateStage:
    name = "generate"
    required = True

    def __init__(self, settings: RagSettings, assembler: PromptAssembler, llm: LlmClient, breakers: BreakerRegistry,
                 gate: Optional[LlmGate] = None) -> None:
        self.settings, self.assembler, self.llm, self.breakers = settings, assembler, llm, breakers
        self.gate = gate or LlmGate(settings.llm_max_concurrent, settings.llm_queue_timeout_s)

    def enabled(self, settings: RagSettings) -> bool:
        return True

    def run(self, ctx: RagContext) -> RagContext:
        pack = ctx.evidence
        if pack is None or not pack.items:
            return refuse(ctx, "no_evidence")
        with span("rag.prompt.assemble") as traced:
            bundle = self.assembler.build(ctx.request.question, pack.question_language, pack.items, ctx.trace_id)
            traced.set(rag__prompt__version=bundle.prompt_version, rag__prompt__hash=bundle.prompt_hash, rag__prompt__tokens=bundle.prompt_tokens)
        if bundle.prompt_tokens > self.settings.llm_num_ctx - self.settings.llm_max_output_tokens:
            return refuse(ctx, "context_too_large")
        breaker = self.breakers.get("llm")
        if not breaker.allow():
            return refuse(ctx.degrade("generate:circuit_open"), "generation_unavailable")
        with span("rag.llm.queue_wait") as waited:
            waited_from = time.perf_counter()
            admitted = self.gate.acquire()
            queue_ms = (time.perf_counter() - waited_from) * 1000
            if not admitted:
                waited.mark("timeout", "queue_timeout")
        if not admitted:
            breaker.record_neutral()
            return refuse(ctx.degrade("generate:busy"), "system_busy")
        with span("rag.llm.chat", gen_ai__operation__name="chat", gen_ai__system="anthropic" if is_claude(self.settings) else "ollama", gen_ai__request__model=model_name(self.settings),
                  gen_ai__request__max_tokens=self.settings.llm_max_output_tokens, gen_ai__request__seed=self.settings.llm_seed,
                  gen_ai__request__temperature=0) as call:
            try:
                reply = self.llm.chat(bundle.messages, answer_schema([item.source_id for item in pack.items], self.settings))
                output = ModelOutput.model_validate_json(reply.text)
            except LlmError as error:
                breaker.record_failure(type(error).__name__)
                call.mark(status_for_error(type(error).__name__), type(error).__name__)
                return refuse(ctx.degrade(f"generate:{type(error).__name__}"), "generation_invalid" if isinstance(error, LlmBadReply) else "generation_unavailable")
            except (ValidationError, ValueError):  # the reply was JSON of the wrong shape: the schema should have prevented it
                breaker.record_failure("InvalidOutput")
                call.mark("failure", "InvalidOutput")
                return refuse(ctx.degrade("generate:InvalidOutput"), "generation_invalid")
            finally:
                self.gate.release()
            call.set(gen_ai__usage__input_tokens=reply.prompt_tokens, gen_ai__usage__output_tokens=reply.output_tokens,
                     rag__llm__load_ms=reply.load_ms, rag__llm__cold_start=reply.load_ms >= 1000.0)
        breaker.record_success()
        return ctx.but(generation=Generation(output=output, model=reply.model, prompt_version=bundle.prompt_version, prompt_hash=bundle.prompt_hash,
                                             prompt_tokens=reply.prompt_tokens or bundle.prompt_tokens, output_tokens=reply.output_tokens,
                                             latency_ms=reply.latency_ms, queue_ms=queue_ms, load_ms=reply.load_ms))
