import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (actions, admin, analytics, archive, chat_export, chat_intent, chat_uploads, chunk_vectors, desktop_files, discover, document_files, documents, events, followups, history, images, jobs, kg, metrics, mobile_update, notifications, pipeline_control, project_agent, quality, rag_answers, rag_ops, search, search_fusion, validation, voice_audio, voice_chat)
from app.petition.api import cases, chats, template_builds, template_download, templates
from app.core.fsutil import ensure_data_dirs
from app.core.request_context import RequestUserMiddleware
from app.core.logging_setup import setup_logging

setup_logging()
ensure_data_dirs()

app = FastAPI(title="Lawyer AI Ingestion API")
app.add_middleware(RequestUserMiddleware)  # which user is asking, so a Claude call can use that user own token (or none)

origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
origins += [o.strip() for o in os.environ.get("DASHBOARD_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"],
)

@app.on_event("startup")
def resume_template_builds() -> None:
    """Petitions that were queued or running when the server stopped are queued again; a ZIP being unpacked carries on."""
    from app.petition.services import batch_service

    try:
        batch_service.resume_unfinished()
    except Exception as exc:  # noqa: BLE001 - the API must start even if the database is not ready or not migrated yet
        logging.getLogger("app.template_builder").error("could not resume template builds: %s", type(exc).__name__)


@app.on_event("startup")
def check_rag_settings() -> None:
    """An invalid RAG_* value stops the server from starting, with one message that lists every problem. With the endpoint on, the
    question-embedding model is loaded in the background now: loaded on the first question it overran the search timeout."""
    if rag_answers.get_settings().endpoint_enabled:
        rag_answers.warm_embedder_in_background()


@app.on_event("startup")
def start_kg_auto_ingest() -> None:
    """KG_AUTO_INGEST=1 (default off): new chunks are added to the knowledge graph in the background. Does nothing otherwise."""
    from app.kg import auto_ingest
    auto_ingest.start()


for module in (admin, discover, followups, voice_audio, voice_chat, metrics, documents, document_files, chunk_vectors, validation, jobs, events, actions, pipeline_control, quality,
               images, archive, analytics, search, search_fusion, rag_answers, rag_ops, kg, chat_export, chat_intent, chat_uploads, mobile_update, project_agent, desktop_files, history, notifications, templates, template_download, chats, cases, template_builds):
    app.include_router(module.router)
app.include_router(history.shared_router)  # the public, read-only link of a shared conversation
