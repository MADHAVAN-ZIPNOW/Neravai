import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (actions, archive, cases, chats, chunk_vectors, document_files, documents, events, images, jobs,
                     metrics,
                     pipeline_control, quality, template_download, templates, validation)
from app.core.fsutil import ensure_data_dirs
from app.core.logging_setup import setup_logging

setup_logging()
ensure_data_dirs()

app = FastAPI(title="Lawyer AI Ingestion API")

origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
origins += [o.strip() for o in os.environ.get("DASHBOARD_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"],
)

for module in (metrics, documents, document_files, chunk_vectors, validation, jobs, events, actions, pipeline_control, quality,
               images, archive, templates, template_download, chats, cases):
    app.include_router(module.router)
