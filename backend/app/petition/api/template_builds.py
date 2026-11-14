"""Template builder endpoints: upload a petition, watch the build, review, adjust, save and discard.
Admins see every build; an uploader sees their own. Approving a template is in templates.py (admin only)."""
import logging

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import require_admin, require_upload
from app.petition.api.template_deps import get_session
from app.petition.db.build_repository import BuildRepository
from app.petition.schemas.builder_schema import (BuildDetail, BuildEditRequest, BuildList, BuildSummary, SaveBuildRequest)
from app.petition.schemas.template_schema import SaveResult
from app.petition.services import build_save, build_service
from app.petition.services.build_service import BuildError

router = APIRouter(prefix="/api/template-builds", tags=["template-builder"])
log = logging.getLogger("app.template_builder_api")
MAX_UPLOAD = 25 * 1024 * 1024


def _is_admin(user: dict) -> bool:
    return user["role"] == "admin"


def _guard(call):
    """Turns service errors into safe HTTP answers: no stack traces, no client text, no database details."""
    try:
        return call()
    except BuildError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except SQLAlchemyError as exc:
        log.error("template builder database error: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The database is temporarily unavailable") from exc


@router.post("", response_model=BuildSummary, status_code=202)
def upload_petition(file: UploadFile = File(...), session: Session = Depends(get_session),
                    user: dict = Depends(require_upload)) -> BuildSummary:
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="The file is larger than 25 MB")
    row = _guard(lambda: build_service.submit_build(session, user["username"], file.filename or "petition", data))
    return build_service.summary_of(row)


@router.get("", response_model=BuildList)
def list_builds(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), session: Session = Depends(get_session),
                user: dict = Depends(require_upload)) -> BuildList:
    def call() -> BuildList:
        with session.begin():
            repo = BuildRepository(session)
            repo.recover_stale()
            rows, total = repo.list_builds(user["username"], _is_admin(user), limit, offset)
            return BuildList(items=[build_service.summary_of(r) for r in rows], total=total)
    return _guard(call)


@router.get("/{build_id}", response_model=BuildDetail)
def get_build(build_id: int, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BuildDetail:
    def call() -> BuildDetail:
        with session.begin():
            row = build_service.get_owned(session, user["username"], build_id, _is_admin(user))
            events = BuildRepository(session).events(build_id)
            final = None
            if row.status == "ready_for_review":
                try:
                    final = build_save.final_identity(session, row)
                except BuildError:
                    final = None
            return build_service.detail_of(row, events, final and final["name"], final and final["version"])
    return _guard(call)


@router.patch("/{build_id}", response_model=BuildSummary)
def edit_build(build_id: int, request: BuildEditRequest, session: Session = Depends(get_session),
               user: dict = Depends(require_upload)) -> BuildSummary:
    row = _guard(lambda: build_save.edit_build(session, user["username"], build_id, _is_admin(user), request))
    return build_service.summary_of(row)


@router.post("/{build_id}/save", response_model=SaveResult, status_code=201)
def save_build(build_id: int, request: SaveBuildRequest, session: Session = Depends(get_session),
               user: dict = Depends(require_upload)) -> SaveResult:
    result, _final = _guard(lambda: build_save.save_build(session, user["username"], build_id, _is_admin(user), request.status))
    return result


@router.post("/{build_id}/publish", response_model=SaveResult, status_code=201)
def publish_build(build_id: int, session: Session = Depends(get_session), user: dict = Depends(require_admin)) -> SaveResult:
    """Save and approve in one step (admin only): the upload is new, so users can use it straight away."""
    return _guard(lambda: build_save.publish_build(session, user["username"], build_id, True))


@router.post("/{build_id}/retry", response_model=BuildSummary, status_code=202)
def retry_build(build_id: int, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BuildSummary:
    row = _guard(lambda: build_service.retry_build(session, user["username"], build_id, _is_admin(user)))
    return build_service.summary_of(row)


@router.delete("/{build_id}", status_code=204)
def discard_build(build_id: int, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> None:
    _guard(lambda: build_service.discard_build(session, user["username"], build_id, _is_admin(user)))
