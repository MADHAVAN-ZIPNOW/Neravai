"""Case endpoints: edit details, choose a template, generate the DOCX draft, download it as DOCX or PDF."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.petition.api.assistant_deps import assistant_errors
from app.api.auth import require_upload
from app.db.usage_repo import record_event
from app.petition.api.template_deps import get_session
from app.petition.db.case_repository import CaseRepository
from app.petition.schemas.chat_schema import (CaseEditRequest, CaseView, GeneratedDocumentList, GenerateResponse,
                                              SelectTemplateRequest)
from app.petition.services import case_service
from app.petition.services.generated_storage import GeneratedStorage
from app.petition.services.local_template_storage import DOCX_TYPE, InvalidTemplatePath, StorageError, TemplateFileMissing
from app.petition.services.pdf_export import PdfError, docx_to_pdf

router = APIRouter(prefix="/api", tags=["assistant"])
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.patch("/cases/{case_id}", response_model=CaseView,
             summary="Edit the details of a case",
             description=(
                 "Changes fields of the signed-in user's own case. Available to uploaders and admins. Answers 404 if the case is not theirs and 422 if a change is not valid."),
             responses={404: {"description": "Case not found"}, 422: {"description": "Some changes are not valid"}, 503: {"description": "The database is temporarily unavailable"}})
def edit_case(case_id: uuid.UUID, request: CaseEditRequest, session: Session = Depends(get_session),
              user: dict = Depends(require_upload)) -> CaseView:
    with assistant_errors():
        return case_service.edit_case(session, user["username"], case_id, request.changes)


@router.post("/cases/{case_id}/select-template", response_model=CaseView,
             summary="Choose a template for a case",
             description=(
                 "Attaches the given template_id to the signed-in user's own case. Available to uploaders and admins. Answers 404 if the case is not found and 422 if the template cannot be used here."),
             responses={404: {"description": "Case not found"}, 422: {"description": "This template cannot be used here"}, 503: {"description": "The database is temporarily unavailable"}})
def select_template(case_id: uuid.UUID, request: SelectTemplateRequest, session: Session = Depends(get_session),
                    user: dict = Depends(require_upload)) -> CaseView:
    with assistant_errors():
        return case_service.select_template(session, user["username"], case_id, request.template_id)


@router.post("/cases/{case_id}/generate", response_model=GenerateResponse,
             summary="Generate the DOCX petition draft",
             description=(
                 "Fills the case's chosen template and stores the generated DOCX. Available to uploaders and admins. Answers 409 if no template is chosen or its file is missing, and 422 if required details are missing or placeholders stay unresolved."),
             responses={404: {"description": "Case not found"}, 409: {"description": "No template chosen, or the template file is missing"}, 422: {"description": "Required details are missing or placeholders are unresolved"}, 503: {"description": "The database is temporarily unavailable"}})
def generate(case_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> GenerateResponse:
    with assistant_errors():
        response = case_service.generate_document(session, user["username"], case_id)
    record_event(user["username"], "petition_generated")
    return response


@router.get("/generated-documents", response_model=GeneratedDocumentList,
             summary="List my generated petitions",
             description=(
                 "The signed-in user's own generated petitions, newest first. Available to uploaders and admins. Paged with limit (1-100, default 20) and offset."),
             responses={503: {"description": "The database is temporarily unavailable"}})
def list_generated(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), session: Session = Depends(get_session),
                   user: dict = Depends(require_upload)) -> GeneratedDocumentList:
    """The signed-in user's own generated petitions, newest first."""
    with assistant_errors():
        return case_service.list_generated_documents(session, user["username"], limit, offset)


@router.get("/generated-documents/{document_id}/download",
             summary="Download a generated petition",
             description=(
                 "Only the owner's documents; the file name is generated, never taken from stored text. Available to uploaders and admins. format=docx (default) or pdf; the PDF is made from the DOCX on first request (a few seconds) and kept for next time."),
             responses={404: {"description": "Document or its file not found"}, 500: {"description": "The document file is unavailable"}, 503: {"description": "The PDF could not be prepared; try again"}})
def download_document(document_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload),
                      format: Literal["docx", "pdf"] = Query("docx")) -> FileResponse:
    """Only the owner's documents; the file name is generated, never taken from stored text.
    format=pdf makes the PDF from the DOCX on first request (a few seconds) and keeps it for next time."""
    with assistant_errors():
        document = CaseRepository(session).get_document(user["username"], document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Not found")
    storage = GeneratedStorage()
    try:
        path = storage.path_for(document.file_path)
        if format == "pdf":
            path = storage.existing_pdf(document.file_path) or storage.write_pdf(
                document.file_path, docx_to_pdf(path.read_bytes()))
    except TemplateFileMissing as exc:
        raise HTTPException(status_code=404, detail="Document file not found") from exc
    except (InvalidTemplatePath, StorageError) as exc:
        raise HTTPException(status_code=500, detail="Document file is unavailable") from exc
    except PdfError as exc:
        raise HTTPException(status_code=503, detail="Could not prepare the PDF. Please try again.") from exc
    media_type = "application/pdf" if format == "pdf" else DOCX_TYPE
    record_event(user["username"], "document_used")
    return FileResponse(path, media_type=media_type, headers=NO_STORE, filename=f"petition_{document.id}.{format}")
