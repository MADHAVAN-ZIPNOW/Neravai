import mimetypes
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.api.auth import current_user
from app.core.config import settings
from app.db.connection import db
from app.db.documents_repo import get_latest_normalized_pdf, get_latest_page_text, get_latest_version_files

router = APIRouter(prefix="/api/documents", dependencies=[Depends(current_user)])


def safe_data_path(candidate: Optional[str]) -> Optional[str]:
    """Return the real path only if it exists and lies inside DATA_ROOT (never serve arbitrary files)."""
    if not candidate:
        return None
    root = os.path.realpath(settings.data_root)
    real = os.path.realpath(candidate)
    if os.path.commonpath([root, real]) != root or not os.path.isfile(real):
        return None
    return real


@router.get("/{document_id}/file", summary="Download the original document file",
    description=(
        "Streams the original uploaded file inline so the dashboard can show it next to its chunks. Any signed-in user; answers 404 if the document is unknown or the file is no longer on disk."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "Document not found or file no longer on disk."}})
def get_original_file(document_id: int):
    """Stream the original uploaded file (inline) so the dashboard can show it next to its chunks."""
    with db() as conn:
        version = get_latest_version_files(conn, document_id)
    if not version:
        raise HTTPException(404, "document not found")
    path = safe_data_path(version["storage_key"]) or safe_data_path(version["source_path"])
    if not path:
        raise HTTPException(404, "original file is no longer on disk")
    media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=version["file_name"], content_disposition_type="inline")


@router.get("/{document_id}/viewer", summary="View document as PDF",
    description=(
        "Returns a PDF with the same page numbers as the extracted pages: the original PDF, or the DOCX, DOC or image converted to PDF. Any signed-in user; answers 404 when no viewable PDF exists."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "No viewable PDF for this document."}})
def get_viewable_pdf(document_id: int):
    """PDF with the same page numbers as the extracted pages: the original PDF, or the DOCX/DOC/image converted to PDF."""
    with db() as conn:
        path = safe_data_path(get_latest_normalized_pdf(conn, document_id))
        version = get_latest_version_files(conn, document_id)
    if not path:
        raise HTTPException(404, "no viewable PDF for this document")
    return FileResponse(path, media_type="application/pdf", filename=f"{version['file_name']}.pdf",
                        content_disposition_type="inline")


@router.get("/{document_id}/pages/{page_number}/text", summary="Get extracted text of a page",
    description=(
        "Returns the extracted text of one page of the latest version of a document. Any signed-in user; answers 404 if the page is not found."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 404: {"description": "Page not found."}})
def get_page_text(document_id: int, page_number: int):
    with db() as conn:
        page = get_latest_page_text(conn, document_id, page_number)
    if not page:
        raise HTTPException(404, "page not found")
    return page
