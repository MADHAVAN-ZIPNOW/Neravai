"""Template endpoints: upload (admin), select and classify (any signed-in user)."""
import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import current_user, require_admin
from app.petition.api.template_deps import get_session
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.template_schema import SaveResult, TemplateDocument
from app.petition.schemas.template_select_schema import ClassifyRequest, ClassifyResult, SelectRequest, SelectResponse
from app.petition.services import template_service
from app.petition.services.local_template_storage import MAX_DOCX_BYTES, DocxInvalid, StorageError
from app.petition.services.template_catalog import InvalidJurisdiction, InvalidLanguage, InvalidPetitionType
from app.petition.services.template_intake_classifier import classify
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


@router.post("", response_model=SaveResult, status_code=201)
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


@router.post("/select", response_model=SelectResponse, response_model_exclude_none=True)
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


@router.post("/classify", response_model=ClassifyResult)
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
