"""Template builder endpoints: upload a petition, watch the build, review, adjust, save and discard.
Admins see every build; an uploader sees their own. Approving a template is in templates.py (admin only)."""
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import require_admin, require_upload
from app.petition.api.template_deps import get_session
from app.petition.builder.extract import MAX_BYTES, SUPPORTED_FORMATS
from app.petition.db.build_repository import BuildRepository
from app.petition.schemas.builder_schema import (BatchAccepted, BatchDuplicate, BatchRejected, BatchStatus, BatchUploadResult,
                                                  BuildDetail, BuildEditRequest, SectionEditRequest, BuildList, BuildSummary, FormatInfo,
                                                  SaveBuildRequest, UploadLimits, ZipAccepted)
from app.petition.schemas.template_schema import SaveResult
from app.petition.services import batch_service, build_edit, build_save, build_service, zip_service
from app.petition.services.build_service import BuildError

router = APIRouter(prefix="/api/template-builds", tags=["template-builder"])
log = logging.getLogger("app.template_builder_api")
MAX_UPLOAD = MAX_BYTES
MB = 1024 * 1024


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


@router.post("", response_model=BuildSummary, status_code=202,
             summary="Start a template build from a petition",
             description=(
                 "Uploads one petition file (multipart field file) and queues a template build. Available to uploaders and admins. Answers 413 above the size limit and 422 if the file cannot be accepted."),
             responses={413: {"description": "The file is too large"}, 422: {"description": "The file cannot be accepted"}, 503: {"description": "The database is temporarily unavailable"}})
def upload_petition(file: UploadFile = File(...), session: Session = Depends(get_session),
                    user: dict = Depends(require_upload)) -> BuildSummary:
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail=f"The file is larger than {MAX_UPLOAD // MB} MB")
    row = _guard(lambda: build_service.submit_build(session, user["username"], file.filename or "petition", data))
    return build_service.summary_of(row)


@router.get("/limits", response_model=UploadLimits,
             summary="Get the upload limits",
             description=(
                 "What the upload accepts: file size, files per batch and request, ZIP limits and supported formats. Available to uploaders and admins."))
def upload_limits(user: dict = Depends(require_upload)) -> UploadLimits:
    """What the upload accepts. The screen reads these numbers instead of keeping its own copy."""
    return UploadLimits(max_file_mb=MAX_UPLOAD // MB, max_files_per_batch=batch_service.MAX_FILES_PER_BATCH,
                        files_per_request=batch_service.FILES_PER_REQUEST, max_zip_mb=zip_service.MAX_ZIP_BYTES // MB,
                        max_zip_members=zip_service.MAX_ZIP_MEMBERS, formats=[FormatInfo(**f) for f in SUPPORTED_FORMATS])


@router.post("/batch", response_model=BatchUploadResult, status_code=202,
             summary="Upload several petitions as a batch",
             description=(
                 "Several petitions at once (at most files_per_request per call). Send the next call with the returned batch_id, and last=true on the final one so petitions of the same kind can be compared. Available to uploaders and admins; answers 404 for an unknown batch, 409 for a closed batch and 422 for too many files."),
             responses={404: {"description": "Batch not found"}, 409: {"description": "The batch is already closed"}, 422: {"description": "Too many files"}, 503: {"description": "The database is temporarily unavailable"}})
def upload_batch(files: list[UploadFile] = File(...), batch_id: Optional[uuid.UUID] = Query(None), last: bool = Query(False),
                 session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BatchUploadResult:
    """Several petitions at once (at most files_per_request per call). Send the next call with the returned batch_id, and
    last=true on the final one so the petitions of the same kind can then be compared with each other."""
    readers = [(f.filename or "petition", (lambda f=f: f.file.read(MAX_UPLOAD + 1))) for f in files]
    result = _guard(lambda: batch_service.submit_files(session, user["username"], _is_admin(user), readers, batch_id, last))
    return BatchUploadResult(
        batch_id=result.batch_id,
        accepted=[BatchAccepted(build=build_service.summary_of(row), notes=notes) for row, notes in result.accepted],
        duplicates=[BatchDuplicate(**d) for d in result.duplicates], rejected=[BatchRejected(**r) for r in result.rejected])


@router.post("/batch/zip", response_model=ZipAccepted, status_code=202,
             summary="Upload a ZIP of petitions",
             description=(
                 "One ZIP holding many petitions. It is checked now and unpacked in the background into its own batch. Available to uploaders and admins; answers 413 for an oversized ZIP and 422 for an invalid, empty, password-protected or oversized ZIP."),
             responses={413: {"description": "The ZIP is too large"}, 422: {"description": "The ZIP is invalid, empty, protected or too big when unpacked"}, 507: {"description": "Not enough disk space to store or unpack the ZIP"}})
def upload_zip(file: UploadFile = File(...), session: Session = Depends(get_session),
               user: dict = Depends(require_upload)) -> ZipAccepted:
    """One ZIP holding many petitions. It is checked now and unpacked in the background into its own batch."""
    batch_id = _guard(lambda: zip_service.submit_zip(session, user["username"], file.file))
    return ZipAccepted(batch_id=batch_id, unpack_status="queued")


@router.get("/batches/{batch_id}", response_model=BatchStatus,
             summary="Get the status of a batch",
             description=(
                 "Progress of one upload batch. Available to uploaders and admins; admins see every batch, an uploader only their own. Answers 404 if not found."),
             responses={404: {"description": "Batch not found"}, 503: {"description": "The database is temporarily unavailable"}})
def get_batch(batch_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BatchStatus:
    return BatchStatus(**_guard(lambda: batch_service.batch_status(session, user["username"], _is_admin(user), batch_id)))


@router.get("", response_model=BuildList,
             summary="List template builds",
             description=(
                 "Admins see every build; an uploader sees their own. Paged with limit (1-100, default 20) and offset."),
             responses={503: {"description": "The database is temporarily unavailable"}})
def list_builds(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), session: Session = Depends(get_session),
                user: dict = Depends(require_upload)) -> BuildList:
    def call() -> BuildList:
        with session.begin():
            repo = BuildRepository(session)
            repo.recover_stale()
            rows, total = repo.list_builds(user["username"], _is_admin(user), limit, offset)
            return BuildList(items=[build_service.summary_of(r) for r in rows], total=total)
    return _guard(call)


@router.get("/{build_id}", response_model=BuildDetail,
             summary="Get a build with its report",
             description=(
                 "Returns the build, its events and, when ready for review, a fresh comparison with stored templates. Available to uploaders and admins; admins see every build, an uploader only their own. Answers 404 if not found."),
             responses={404: {"description": "Build not found"}, 503: {"description": "The database is temporarily unavailable"}})
def get_build(build_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BuildDetail:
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
            detail = build_service.detail_of(row, events, final and final["name"], final and final["version"])
            if row.status == "ready_for_review":  # the screen shows the comparison with what is stored now, not at build time
                detail.report = {**detail.report, "match": build_save.fresh_match(session, row)}
            return detail
    return _guard(call)


@router.patch("/{build_id}", response_model=BuildSummary,
             summary="Adjust a build before saving",
             description=(
                 "Changes the choices of a build that is ready for review. Available to uploaders and admins (own builds; admins any). Answers 404 if not found, 409 if the build is not ready for review and 422 if a choice is not valid."),
             responses={404: {"description": "Build not found"}, 409: {"description": "Only a build that is ready for review can be changed"}, 422: {"description": "A choice is not valid"}})
def edit_build(build_id: uuid.UUID, request: BuildEditRequest, session: Session = Depends(get_session),
               user: dict = Depends(require_upload)) -> BuildSummary:
    row = _guard(lambda: build_save.edit_build(session, user["username"], build_id, _is_admin(user), request))
    return build_service.summary_of(row)


@router.patch("/{build_id}/sections/{section_id}", response_model=BuildDetail,
             summary="Edit the text of a build section",
             description=(
                 "Replaces the text of one section and returns the updated build. Available to uploaders and admins. Answers 404 for an unknown build or section, 409 if the build is not ready for review and 422 for empty, too long or unsafe text (unknown placeholder, client detail left in)."),
             responses={404: {"description": "Build or section not found"}, 409: {"description": "Only a build that is ready for review can be changed"}, 422: {"description": "The section text is not valid"}})
def edit_section(build_id: uuid.UUID, section_id: str, request: SectionEditRequest, session: Session = Depends(get_session),
                 user: dict = Depends(require_upload)) -> BuildDetail:
    _guard(lambda: build_edit.edit_section(session, user["username"], build_id, _is_admin(user), section_id, request.text))
    return get_build(build_id, session, user)


@router.delete("/{build_id}/sections/{section_id}/edit", response_model=BuildDetail,
             summary="Revert a section edit",
             description=(
                 "Undoes the manual edit of one section and returns the updated build. Available to uploaders and admins. Answers 404 for an unknown build or section and 409 if the build is not ready for review."),
             responses={404: {"description": "Build or section not found"}, 409: {"description": "Only a build that is ready for review can be changed"}})
def revert_section(build_id: uuid.UUID, section_id: str, session: Session = Depends(get_session),
                   user: dict = Depends(require_upload)) -> BuildDetail:
    _guard(lambda: build_edit.revert_section(session, user["username"], build_id, _is_admin(user), section_id))
    return get_build(build_id, session, user)


@router.post("/{build_id}/save", response_model=SaveResult, status_code=201,
             summary="Save a build as a template",
             description=(
                 "Saves the reviewed build as a template with the requested status. Available to uploaders and admins. Answers 409 if the build is not ready, a check failed, the wording duplicates a stored template or the template to continue is missing, and 422 if the template fails validation or needs base_template_id."),
             responses={404: {"description": "Build not found"}, 409: {"description": "The build cannot be saved as asked"}, 422: {"description": "The template failed validation"}})
def save_build(build_id: uuid.UUID, request: SaveBuildRequest, session: Session = Depends(get_session),
               user: dict = Depends(require_upload)) -> SaveResult:
    result, _final = _guard(lambda: build_save.save_build(session, user["username"], build_id, _is_admin(user), request.status))
    return result


@router.post("/{build_id}/publish", response_model=SaveResult, status_code=201,
             summary="Save and approve a build",
             description=(
                 "Admin only. Save and approve in one step: the upload is new, so users can use it straight away. Same 404, 409 and 422 answers as save."),
             responses={404: {"description": "Build not found"}, 409: {"description": "The build cannot be saved as asked"}, 422: {"description": "The template failed validation"}})
def publish_build(build_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_admin)) -> SaveResult:
    """Save and approve in one step (admin only): the upload is new, so users can use it straight away."""
    return _guard(lambda: build_save.publish_build(session, user["username"], build_id, True))


@router.post("/{build_id}/retry", response_model=BuildSummary, status_code=202,
             summary="Retry a failed build",
             description=(
                 "Queues a failed build again. Available to uploaders and admins. Answers 404 if not found and 409 unless the build failed and its file is still stored."),
             responses={404: {"description": "Build not found"}, 409: {"description": "Only a failed build whose file is still stored can be retried"}})
def retry_build(build_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> BuildSummary:
    row = _guard(lambda: build_service.retry_build(session, user["username"], build_id, _is_admin(user)))
    return build_service.summary_of(row)


@router.delete("/{build_id}", status_code=204,
             summary="Discard a build",
             description=(
                 "Discards a build that is no longer running. Available to uploaders and admins. Answers 404 if not found and 409 while the build is still running or already finished."),
             responses={404: {"description": "Build not found"}, 409: {"description": "The build is running or already finished"}})
def discard_build(build_id: uuid.UUID, session: Session = Depends(get_session), user: dict = Depends(require_upload)) -> None:
    _guard(lambda: build_service.discard_build(session, user["username"], build_id, _is_admin(user)))
