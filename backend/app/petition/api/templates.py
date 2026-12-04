"""Template endpoints: upload (admin), select and classify (any signed-in user)."""
import uuid
import json
import logging

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import current_user, require_admin
from app.petition.api.template_deps import get_session
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.template_schema import SaveResult, TemplateDocument
from app.petition.schemas.template_select_schema import ClassifyRequest, ClassifyResult, SelectRequest, SelectResponse
from app.petition.schemas.builder_schema import ApproveRequest, CatalogResponse, VersionRef
from app.petition.services import build_save, catalog_service, template_service
from app.petition.services.build_service import BuildError
from app.petition.services.local_template_storage import MAX_DOCX_BYTES, DocxInvalid, StorageError
from app.petition.services.template_catalog import (InvalidJurisdiction, InvalidLanguage, InvalidPetitionType, normalize_jurisdiction,
                                                    normalize_language, normalize_petition_type)
from app.petition.services.template_intake_classifier import classify
from app.petition.services.template_updates import waiting_updates
from app.petition.services.template_selection_service import TemplateSelectionService, TemplateSelectionUnavailable
from app.petition.services.template_service import TemplateConflict, TemplateInvalid, TemplateLocked

router = APIRouter(prefix="/api/templates", tags=["templates"])
log = logging.getLogger("app.template_api")
MAX_JSON_BYTES = 2 * 1024 * 1024


def _read_limited(upload: UploadFile, limit: int, label: str) -> bytes:
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"{label} is larger than {limit // (1024 * 1024)} MB")
    return data


def _parse_json(data: bytes) -> tuple[dict, TemplateDocument]:
    try:
        raw = json.loads(data.decode("utf-8"))
        return raw, TemplateDocument.model_validate(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="template_json is not valid UTF-8 JSON") from exc
    except ValidationError as exc:
        # include_input=False keeps the submitted text out of the error response
        raise HTTPException(status_code=422, detail=exc.errors(
            include_url=False, include_context=False, include_input=False)) from exc


@router.post("", response_model=SaveResult, status_code=201,
             summary="Upload a template (admin only)",
             description=(
                 "Admin only. Takes template_json (up to 2 MB) and an optional template_docx, plus allow_update. Answers 409 on a conflict or locked template, 413 for oversized files, 422 for invalid JSON, DOCX or failed validation checks, and 503 if storage is down."),
             responses={409: {"description": "The template conflicts with a stored one or is locked"}, 413: {"description": "A file is too large"}, 422: {"description": "The template or DOCX is not valid"}, 503: {"description": "Template storage is unavailable"}})
def upload_template(template_json: UploadFile = File(...), template_docx: UploadFile = File(None),
                    allow_update: bool = Form(False), session: Session = Depends(get_session),
                    user: dict = Depends(require_admin)) -> SaveResult:
    raw, document = _parse_json(_read_limited(template_json, MAX_JSON_BYTES, "template_json"))
    docx = _read_limited(template_docx, MAX_DOCX_BYTES, "template_docx") if template_docx else None
    try:
        return template_service.save_template(session, document, raw, docx, user["username"], allow_update)
    except TemplateInvalid as exc:
        return JSONResponse(status_code=422, content={"detail": "Template failed validation", "checks": [
            c.model_dump() for c in exc.checks if c.status == "fail"]})
    except (TemplateConflict, TemplateLocked) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DocxInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except StorageError as exc:
        log.error("template_upload storage_error=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Template storage is unavailable") from exc


@router.post("/select", response_model=SelectResponse, response_model_exclude_none=True,
             summary="Select a template by rules",
             description=(
                 "Rule-based choice among approved templates. No AI model is used. Any signed-in user may call it; answers 422 for an unknown petition type, jurisdiction or language and 503 if the service is unavailable."),
             responses={422: {"description": "Unknown petition type, jurisdiction or language"}, 503: {"description": "Template service is temporarily unavailable"}})
def select_template(request: SelectRequest, session: Session = Depends(get_session),
                    user: dict = Depends(current_user)) -> SelectResponse:
    """Rule-based choice among approved templates. No AI model is used."""
    service = TemplateSelectionService(TemplateSelectionRepository(session))
    try:
        return service.select(request, user["username"])
    except (InvalidPetitionType, InvalidJurisdiction, InvalidLanguage) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TemplateSelectionUnavailable as exc:
        raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc


@router.post("/classify", response_model=ClassifyResult,
             summary="Classify a lawyer's request",
             description=(
                 "Reads a lawyer's request and reports petition type, jurisdiction, language and what is missing. It does not choose a template; call /select with its answers. Any signed-in user may call it; the request text is never logged."),
             responses={503: {"description": "Template service is temporarily unavailable"}})
def classify_request(request: ClassifyRequest, session: Session = Depends(get_session),
                     user: dict = Depends(current_user)) -> ClassifyResult:
    """Reads a lawyer's request and reports petition type, jurisdiction, language and what is missing.
    It does not choose a template; call /select with its answers. The request text is never logged."""
    categories = request.available_template_categories
    if categories is None:
        try:
            categories = TemplateSelectionRepository(session).list_approved_petition_types()
        except SQLAlchemyError as exc:
            log.error("template_classify database_error=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc
    result = classify(request.lawyer_request, categories)
    log.info("template_classify user=%s status=%s petition_type=%s jurisdiction=%s language=%s ground=%s "
             "confidence=%.2f", user["username"], result.status, result.petition_type, result.jurisdiction,
             result.language, result.legal_ground, result.confidence)
    return result


@router.get("/catalog", response_model=CatalogResponse,
             summary="List usable template variants",
             description=(
                 "Every usable variant of a petition type with all its versions, newest first. Any signed-in user may call it; the petition_type, jurisdiction and language filters are optional and answer 422 if unknown."),
             responses={422: {"description": "Unknown petition type, jurisdiction or language"}, 503: {"description": "Template service is temporarily unavailable"}})
def catalog(petition_type: Optional[str] = Query(None, max_length=120), jurisdiction: Optional[str] = Query(None, max_length=120),
            language: Optional[str] = Query(None, max_length=30), session: Session = Depends(get_session),
            user: dict = Depends(current_user)) -> CatalogResponse:
    """Every usable variant of a petition type with all its versions, newest first. Filters are optional."""
    try:
        wanted = (normalize_petition_type(petition_type) if petition_type else None,
                  normalize_jurisdiction(jurisdiction) if jurisdiction else None,
                  normalize_language(language) if language else None)
    except (InvalidPetitionType, InvalidJurisdiction, InvalidLanguage) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        return catalog_service.list_variants(session, *wanted)
    except SQLAlchemyError as exc:
        log.error("template_catalog database_error=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc


@router.get("/updates",
             summary="List drafts waiting for approval",
             description=(
                 "Admin only. Draft versions waiting for approval that follow an approved one (e.g. Claude's corrections), with the changed sections."),
             responses={503: {"description": "Template service is temporarily unavailable"}})
def template_updates(session: Session = Depends(get_session), user: dict = Depends(require_admin)) -> dict:
    """Draft versions waiting for approval that follow an approved one (e.g. Claude's corrections), with the changed sections."""
    try:
        return {"updates": waiting_updates(session)}
    except SQLAlchemyError as exc:
        log.error("template_updates database_error=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc


@router.post("/{template_id}/approve", response_model=VersionRef,
             summary="Approve a template version",
             description=(
                 "Admin only. A lawyer's approval makes the template usable in production and is recorded in the audit log. Answers 404 if not found and 409 if it is already approved."),
             responses={404: {"description": "Template not found"}, 409: {"description": "This template is already approved"}, 503: {"description": "Template service is temporarily unavailable"}})
def approve(template_id: uuid.UUID, request: ApproveRequest, session: Session = Depends(get_session),
            user: dict = Depends(require_admin)) -> VersionRef:
    """A lawyer's approval makes the template usable in production. Admin only; recorded in the audit log."""
    try:
        row = build_save.approve_template(session, user["username"], template_id)
    except BuildError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except SQLAlchemyError as exc:
        log.error("template_approve database_error=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc
    return VersionRef(template_id=row.id, version=row.version, status=row.status)
