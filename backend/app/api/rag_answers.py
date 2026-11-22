"""POST /api/v1/rag/answers: a grounded answer from the user's own documents, with verified citations, or a refusal.

Off by default (RAG_ENDPOINT_ENABLED): while off the routes answer 404 as if they did not exist, even before login is checked. While on, audit
logging is mandatory (the settings refuse to start otherwise). The audit line holds user, role, trace id, filter names, status and timing:
never the question, the answer or any document text. The petition chat endpoints are separate and untouched.
"""
import logging
import threading
import time
from functools import lru_cache
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user, require_admin
from app.rag.generation.providers import is_claude, model_name
from app.rag.metrics import METRICS
from app.rag.models import RagAnswer, RagRequest, UserScope, new_trace_id
from app.rag.observability.tracing import span
from app.rag.service import RagService
from app.rag.verification.answer_writer import rewrite
from app.rag.settings import RagSettings
from app.search.access import scope_for_user

audit = logging.getLogger("rag.audit")
ROUTE = "/api/v1/rag/answers"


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


def warm_embedder_in_background() -> None:
    def load() -> None:
        try:
            from app.pipeline.embed_stage import get_model
            get_model()
        except Exception as error:  # noqa: BLE001 - a failed warm-up only means the first question loads the model itself
            logging.getLogger("rag.service").error("rag.warmup failed error=%s", type(error).__name__)
    threading.Thread(target=load, name="rag-embedder-warmup", daemon=True).start()


def endpoint_enabled(settings: RagSettings = Depends(get_settings)) -> None:
    if not settings.endpoint_enabled:
        raise HTTPException(404, "Not Found")


router = APIRouter(prefix="/api/v1/rag", tags=["rag"], dependencies=[Depends(endpoint_enabled)])


def filter_names(request: RagRequest) -> list:
    return sorted(name for name, value in request.filters.model_dump().items() if value not in (None, [], ""))


@router.post("/answers", response_model=RagAnswer)
def create_answer(request: RagRequest, user: dict = Depends(current_user), service: RagService = Depends(get_service),
                  settings: RagSettings = Depends(get_settings)) -> RagAnswer:
    """Retrieve, build the context, generate with the local model, then verify every citation. `history` and `conversation_id` are
    accepted and not used yet; `options.as_of` is not supported yet and is refused rather than ignored."""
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
        answer = service.answer(request, scope)
        if is_claude(service.settings):
            with span("rag.answer_writer"):
                answer = rewrite(request.question, answer, service.settings.claude_model, service.settings.claude_effort)
        with span("rag.api.response"):
            audit.info("rag.audit trace=%s user=%s role=%s filters=%s status=%s confidence=%s citations=%d degraded=%s conversation=%s latency_ms=%d",
                       answer.trace_id, user["username"], user["role"], filter_names(request), answer.status, answer.confidence,
                       len(answer.citations), answer.retrieval.degraded, request.conversation_id, (time.perf_counter() - started) * 1000)
        root.set(http__response__status_code=200, rag__answer__status=answer.status)
        return answer


@router.get("/models")
def rag_models(_user: dict = Depends(current_user), settings: RagSettings = Depends(get_settings)) -> dict:
    """The answer models a user may pick (only when Claude answers; local Gemma is one fixed model) and the server's default."""
    if not is_claude(settings):
        return {"provider": settings.llm_provider, "default": None, "models": [{"id": None, "label": model_name(settings), "note": "local model"}]}
    default = next((alias for alias, (full, _, _) in CLAUDE_MODELS.items() if full == settings.claude_model), None)
    return {"provider": settings.llm_provider, "default": default,
            "models": [{"id": alias, "label": label, "note": note} for alias, (_, label, note) in CLAUDE_MODELS.items()]}


@router.get("/metrics")
def rag_metrics(_admin: dict = Depends(require_admin)) -> dict:
    """Counts, codes and timings of the answers since the server started (admin only)."""
    return METRICS.snapshot()
