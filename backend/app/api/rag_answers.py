"""POST /api/v1/rag/answers: a grounded answer from the user's own documents, with verified citations, or a refusal.

Off by default (RAG_ENDPOINT_ENABLED): while off the routes answer 404 as if they did not exist, even before login is checked. While on, audit
logging is mandatory (the settings refuse to start otherwise). The audit line holds user, role, trace id, filter names, status and timing:
never the question, the answer or any document text. The petition chat endpoints are separate and untouched.
"""
import logging
import os
import re
import threading
import time
from functools import lru_cache
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user, require_admin
from app.db.usage_repo import record_event
from app.rag.generation.providers import is_claude, model_name
from app.rag.metrics import METRICS
from app.rag.models import RagAnswer, RagRequest, UserScope, new_trace_id
from app.rag.observability.tracing import span
from app.rag.service import RagService
from app.rag.verification.answer_writer import enabled as claude_wording_on, rewrite
from app.rag.settings import RagSettings
from app.search.access import scope_for_user
from app.services import answer_history
from app.services.general_chat import conversation_context_enabled, looks_like_follow_up, standalone_question

audit = logging.getLogger("rag.audit")
ROUTE = "/api/v1/rag/answers"
CITATION_MARKER = re.compile(r"\[\d+\]")


@lru_cache(maxsize=1)
def get_settings() -> RagSettings:
    return RagSettings.from_env()  # an invalid RAG_* value stops the first use with one clear message


@lru_cache(maxsize=1)
def get_service() -> RagService:
    return RagService(get_settings())


# The Claude models a user may pick per question (options.model). Each gets its own service, built on first use, whose settings name
# that model, so caches, metrics and traces never mix two models.
CLAUDE_MODELS = {"opus": ("claude-opus-5-5", "Claude Opus", "Deepest reading, for long or tricky files"),
                 "sonnet": ("claude-sonnet-5-5", "Claude Sonnet", "Balanced: good for most questions"),
                 "haiku": ("claude-haiku-5-5", "Claude Haiku", "Fastest, for quick questions")}
_services: Dict[str, RagService] = {}
_services_lock = threading.Lock()


def service_for(model: Optional[str], default: RagService) -> RagService:
    settings = get_settings()
    if model is None or not is_claude(settings) or CLAUDE_MODELS[model][0] == settings.claude_model:
        return default
    with _services_lock:
        if model not in _services:
            _services[model] = RagService(settings.model_copy(update={"claude_model": CLAUDE_MODELS[model][0]}))
        return _services[model]


def warm_kg_connection() -> None:
    """With KG_ENABLED=1, open the Neo4j connection now (and load the driver) so the first question does not pay for it. Never raises: if the graph is
    down, searches simply return nothing and RAG carries on."""
    try:
        from app.kg import settings as kg_settings
        if kg_settings.load().enabled:
            from app.kg.graphstore import driver as graph_driver
            graph_driver.verify()
    except Exception as error:  # noqa: BLE001
        logging.getLogger("rag.service").warning("kg.warmup skipped error=%s", type(error).__name__)


EMBEDDER = {"state": "idle", "seconds": None}   # idle | loading | ready | failed: what /api/v1/rag/ready reports


def warm_embedder_in_background() -> None:
    """Load the question-embedding model (multilingual-e5-base, CPU) and run one encode so the first real question is fast.

    RAG_EMBEDDER_PRELOAD=blocking makes the server finish this BEFORE it accepts requests (startup takes about a minute, then no question ever meets a
    cold model); the default stays "background" (the server starts at once; until the model is ready, dense search can time out while BM25 still answers,
    and /api/v1/rag/ready says "loading")."""
    def load() -> None:
        started = time.perf_counter()
        EMBEDDER["state"] = "loading"
        try:
            from app.pipeline.embed_stage import get_model
            from app.search.query_embedder import embed_query
            get_model()
            embed_query("warm up")
            EMBEDDER.update(state="ready", seconds=round(time.perf_counter() - started, 1))
            warm_kg_connection()
        except Exception as error:  # noqa: BLE001 - a failed warm-up only means the first question loads the model itself
            EMBEDDER.update(state="failed", seconds=round(time.perf_counter() - started, 1))
            logging.getLogger("rag.service").error("rag.warmup failed error=%s", type(error).__name__)
    if (os.environ.get("RAG_EMBEDDER_PRELOAD") or "background").strip().lower() == "blocking":
        load()
        return
    threading.Thread(target=load, name="rag-embedder-warmup", daemon=True).start()


def endpoint_enabled(settings: RagSettings = Depends(get_settings)) -> None:
    if not settings.endpoint_enabled:
        raise HTTPException(404, "Not Found")


router = APIRouter(prefix="/api/v1/rag", tags=["rag"], dependencies=[Depends(endpoint_enabled)])


def claude_wording(question: str, settings: RagSettings):
    """The service's last step on a verified answer: Claude writes the final wording (answer_writer.rewrite). It runs inside the service, before the answer is
    cached, so a repeated question gets the finished answer from the cache without another model call. The wording is cacheable when Claude actually wrote it
    (Claude's text keeps the [n] source markers; the code-built fallback has none, and a FALLBACK is never stored: Claude may be back a moment later) or when
    the wording step is switched off on purpose (RAG_CLAUDE_WRITES_ANSWER=false: the code-built text is then the final answer, and a stable one)."""
    def finalize(answer: RagAnswer):
        written = rewrite(question, answer, settings.claude_model, settings.claude_effort)
        return written, bool(CITATION_MARKER.search(written.answer or "")) or not claude_wording_on()
    return finalize


def standalone_request(request: RagRequest, user: dict, scope: UserScope, settings: RagSettings) -> RagRequest:
    """A short follow-up ("and the second accused?") is rewritten into a standalone question from the earlier turns of the caller's own saved
    conversation (ownership and document access are checked in answer_history.recent_context), so retrieval, the answer and the cache work on a
    question that means something by itself. Used for processing only: the caller still saves what the user typed. Any other question, a chat
    without saved turns, a failed rewrite or CHAT_CONVERSATION_CONTEXT=false returns the request unchanged. History sent by the client is not used."""
    if request.conversation_id is None or not conversation_context_enabled() or not looks_like_follow_up(request.question):
        return request
    context = answer_history.recent_context(user["username"], request.conversation_id, scope.access, settings.history_max_turns)
    standalone = standalone_question(request.question, context, settings.claude_model)
    if standalone == request.question:
        return request
    return request.model_copy(update={"question": standalone, "history": []})  # no history: the cache key is the standalone question alone


def filter_names(request: RagRequest) -> list:
    return sorted(name for name, value in request.filters.model_dump().items() if value not in (None, [], ""))


@router.post("/answers", response_model=RagAnswer,
        summary="Answer a question with citations",
        description="Retrieves from the user's own documents, generates an answer and verifies every citation, or refuses. Any signed-in user may call it; the body holds the question, filters and options (such as the model). Answers 422 if options.as_of is set (not supported yet) or the question is too long, 401 if not signed in, and 404 while the RAG endpoint is switched off. `history` and `conversation_id` are accepted and not used yet.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "RAG endpoint is switched off"}, "422": {"description": "options.as_of given, or the question is too long"}})
def create_answer(request: RagRequest, user: dict = Depends(current_user), service: RagService = Depends(get_service),
                  settings: RagSettings = Depends(get_settings)) -> RagAnswer:
    """Retrieve, build the context, generate with the local model, then verify every citation. `history` is accepted and not used (the context
    comes from the saved conversation); with `conversation_id` (the id of one of the caller's own conversations, see /api/v1/history) a short
    follow-up is first made standalone from that conversation (standalone_request) and the answer is also saved in it, under the question as typed;
    `options.as_of` is not supported yet and is refused rather than ignored."""
    if request.options.as_of is not None:
        raise HTTPException(422, "options.as_of is not supported yet")
    if len(request.question) > settings.question_max_chars:
        raise HTTPException(422, f"the question is longer than {settings.question_max_chars} characters")
    service = service_for(request.options.model, service)
    with service.tracer.request(new_trace_id(), name="rag.request", http__request__method="POST", http__route=ROUTE,
                                rag__endpoint="answers") as root:
        with span("rag.auth") as auth:  # login was checked by the dependency; this is the authorisation scope used by every search
            scope = UserScope(username=user["username"], role=user["role"], access=scope_for_user(user))
            auth.set(enduser__id=user["username"], enduser__role=user["role"])
        started = time.perf_counter()
        typed_question = request.question  # what the user wrote: this is what Answer History keeps
        request = standalone_request(request, user, scope, service.settings)
        answer = service.answer(request, scope, finalize=claude_wording(request.question, service.settings) if is_claude(service.settings) else None)
        if answer.status != "unavailable":  # Answer History: a fresh answer and a cache hit are saved alike; never raises, never logs the text
            answer_history.record_turn(user["username"], request.conversation_id, "ask", typed_question,
                                       answer.answer or (answer.refusal.reason if answer.refusal else None), answer)
        with span("rag.api.response"):
            audit.info("rag.audit trace=%s user=%s role=%s filters=%s status=%s confidence=%s citations=%d degraded=%s conversation=%s latency_ms=%d",
                       answer.trace_id, user["username"], user["role"], filter_names(request), answer.status, answer.confidence,
                       len(answer.citations), answer.retrieval.degraded, request.conversation_id, (time.perf_counter() - started) * 1000)
        root.set(http__response__status_code=200, rag__answer__status=answer.status)
    record_event(user["username"], "question_asked")
    return answer


@router.get("/ready",
        summary="Check embedding model readiness",
        description="Reports whether the question-embedding model is ready; dense search needs it, BM25 does not. Any signed-in user may call it; it returns codes and seconds only. Answers 401 if not signed in and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "RAG endpoint is switched off"}})
def rag_ready(_user: dict = Depends(current_user)) -> dict:
    """Is the question-embedding model ready? Dense search needs it; BM25 does not. Codes and seconds only."""
    return {"embedder": EMBEDDER["state"], "embedder_load_seconds": EMBEDDER["seconds"], "dense_search_ready": EMBEDDER["state"] == "ready",
            "bm25_always_available": True}


@router.get("/models",
        summary="List selectable answer models",
        description="Lists the Claude models a user may pick per question and the server's default; with a local model it lists that one only. Any signed-in user may call it. Answers 401 if not signed in and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "404": {"description": "RAG endpoint is switched off"}})
def rag_models(_user: dict = Depends(current_user), settings: RagSettings = Depends(get_settings)) -> dict:
    """The answer models a user may pick (Claude models only) and the server's default."""
    if not is_claude(settings):
        return {"provider": settings.llm_provider, "default": None, "models": [{"id": None, "label": model_name(settings), "note": "local model"}]}
    default = next((alias for alias, (full, _, _) in CLAUDE_MODELS.items() if full == settings.claude_model), None)
    return {"provider": settings.llm_provider, "default": default,
            "models": [{"id": alias, "label": label, "note": note} for alias, (_, label, note) in CLAUDE_MODELS.items()]}


@router.get("/metrics",
        summary="Get RAG answer metrics",
        description="Returns counts, codes and timings of the answers since the server started. Admin only: 403 for other roles, 401 if not signed in, and 404 while the RAG endpoint is switched off.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "403": {"description": "Admin role required"}, "404": {"description": "RAG endpoint is switched off"}})
def rag_metrics(_admin: dict = Depends(require_admin)) -> dict:
    """Counts, codes and timings of the answers since the server started (admin only)."""
    return METRICS.snapshot()
