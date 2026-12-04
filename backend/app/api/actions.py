import os
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.auth import require_admin, require_upload
from app.core.fsutil import data_dir
from app.services import job_actions
from app.services.job_actions import ActionError

router = APIRouter(prefix="/api")


class ReocrBody(BaseModel):
    dpi: int = 400


def guarded(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except ActionError as error:
        raise HTTPException(error.status_code, str(error))


@router.post("/jobs/{job_id}/retry", summary="Retry a failed job",
    description=(
        "Puts a FAILED or DEAD_LETTER ingestion job back in the queue. Admin only; the job must exist (404) and be in a failed state (409)."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Job not found."}, 409: {"description": "Only FAILED or DEAD_LETTER jobs can be retried."}})
def retry(job_id: int, user: dict = Depends(require_admin)):
    guarded(job_actions.retry_job, job_id, user["username"])
    return {"ok": True}


@router.post("/documents/{document_id}/reprocess", summary="Reprocess a document",
    description=(
        "Starts a new processing job for the latest version of a document and returns the new job id. Admin only; answers 404 if the document or its version does not exist."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Document or version not found."}})
def reprocess(document_id: int, user: dict = Depends(require_admin)):
    job_id = guarded(job_actions.reprocess_document, document_id, user["username"])
    return {"ok": True, "job_id": job_id}


@router.delete("/documents/{document_id}", summary="Delete a document",
    description=(
        "Deletes a document through the job actions service. Admin only; answers 404 if the document does not exist."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Document not found."}})
def delete(document_id: int, user: dict = Depends(require_admin)):
    guarded(job_actions.delete_document, document_id, user["username"])
    return {"ok": True}


@router.post("/documents/{document_id}/pages/{page_number}/approve", summary="Approve a reviewed page",
    description=(
        "Marks a page that needed review as approved and returns the resulting job id. Admin only; answers 404 if the document or page is missing."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Document or page not found."}})
def approve_page(document_id: int, page_number: int, user: dict = Depends(require_admin)):
    return {"ok": True, "job_id": guarded(job_actions.review_page, document_id, page_number, "approve", user["username"])}


@router.post("/documents/{document_id}/pages/{page_number}/reject", summary="Reject a reviewed page",
    description=(
        "Marks a page that needed review as rejected and returns the resulting job id. Admin only; answers 404 if the document or page is missing."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Document or page not found."}})
def reject_page(document_id: int, page_number: int, user: dict = Depends(require_admin)):
    return {"ok": True, "job_id": guarded(job_actions.review_page, document_id, page_number, "reject", user["username"])}


@router.post("/documents/{document_id}/pages/{page_number}/reocr", summary="Re-run OCR on a page",
    description=(
        "Re-runs OCR on one page at the given dpi (default 400) and returns the job id. Admin only; dpi must be 400 or 600 (400 otherwise), and the document or page must exist (404)."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 400: {"description": "dpi must be 400 or 600."}, 404: {"description": "Document or page not found."}})
def reocr_page(document_id: int, page_number: int, body: ReocrBody, user: dict = Depends(require_admin)):
    job_id = guarded(job_actions.review_page, document_id, page_number, "reocr", user["username"], body.dpi)
    return {"ok": True, "job_id": job_id}


@router.post("/upload", dependencies=[Depends(require_upload)], summary="Upload files for ingestion",
    description=(
        "Saves one or more uploaded files into the incoming folder for the watcher to process and returns the accepted file names. Admin or uploader role required; hidden or unnamed files are skipped."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "Uploading needs the admin or uploader role."}})
async def upload(files: List[UploadFile] = File(...)):
    accepted = []
    for item in files:
        name = os.path.basename(item.filename or "")
        if not name or name.startswith("."):
            continue
        target = os.path.join(data_dir("incoming"), "uploads", name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.exists(target):
            stem, ext = os.path.splitext(name)
            target = os.path.join(os.path.dirname(target), f"{stem}__{os.urandom(3).hex()}{ext}")
        with open(target + ".part", "wb") as out:
            while chunk := await item.read(1024 * 1024):
                out.write(chunk)
        os.replace(target + ".part", target)  # watcher ignores .part, so it never reads a half-written file
        accepted.append(name)
    return {"accepted": accepted}
