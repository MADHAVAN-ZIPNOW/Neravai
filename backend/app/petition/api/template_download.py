"""GET /api/templates/{template_id}/download - the only way to read a template file.
Files live outside any served web folder; nothing here mounts them as static files."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.petition.api.template_deps import get_session, require_template_reader
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.services.local_template_storage import DOCX_TYPE, InvalidTemplatePath, LocalTemplateStorage, TemplateFileMissing

router = APIRouter(prefix="/api/templates", tags=["templates"])
log = logging.getLogger("app.template_download")
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.get("/{template_id}/download")
def download_template(template_id: int, session: Session = Depends(get_session),
                      user: dict = Depends(require_template_reader)) -> FileResponse:
    try:
        record = TemplateSelectionRepository(session).get_record(template_id)
    except SQLAlchemyError as exc:
        log.error("template_download database_error=%s user=%s", type(exc).__name__, user["username"])
        raise HTTPException(status_code=503, detail="Template service is temporarily unavailable") from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Template not found")
    if record.status != "approved" and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Only approved templates can be downloaded")
    try:
        path = LocalTemplateStorage().get_template_file_path(template_id, lambda _id: record.file_path)
    except TemplateFileMissing as exc:
        log.warning("template_download missing_file template_id=%s user=%s", template_id, user["username"])
        raise HTTPException(status_code=404, detail="Template file not found") from exc
    except InvalidTemplatePath as exc:
        log.error("template_download invalid_stored_path template_id=%s user=%s", template_id, user["username"])
        raise HTTPException(status_code=500, detail="Template file is unavailable") from exc
    log.info("template_download user=%s template_id=%s version=%s", user["username"], template_id, record.version)
    return FileResponse(path, media_type=DOCX_TYPE, headers=NO_STORE,
                        filename=f"{record.template_name}_v{record.version}.docx")
