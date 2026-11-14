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


@router.post("/jobs/{job_id}/retry")
def retry(job_id: int, user: dict = Depends(require_admin)):
    guarded(job_actions.retry_job, job_id, user["username"])
    return {"ok": True}


@router.post("/documents/{document_id}/reprocess")
def reprocess(document_id: int, user: dict = Depends(require_admin)):
    job_id = guarded(job_actions.reprocess_document, document_id, user["username"])
    return {"ok": True, "job_id": job_id}


@router.delete("/documents/{document_id}")
def delete(document_id: int, user: dict = Depends(require_admin)):
    guarded(job_actions.delete_document, document_id, user["username"])
    return {"ok": True}


@router.post("/documents/{document_id}/pages/{page_number}/approve")
def approve_page(document_id: int, page_number: int, user: dict = Depends(require_admin)):
    return {"ok": True, "job_id": guarded(job_actions.review_page, document_id, page_number, "approve", user["username"])}


@router.post("/documents/{document_id}/pages/{page_number}/reject")
def reject_page(document_id: int, page_number: int, user: dict = Depends(require_admin)):
    return {"ok": True, "job_id": guarded(job_actions.review_page, document_id, page_number, "reject", user["username"])}


@router.post("/documents/{document_id}/pages/{page_number}/reocr")
def reocr_page(document_id: int, page_number: int, body: ReocrBody, user: dict = Depends(require_admin)):
    job_id = guarded(job_actions.review_page, document_id, page_number, "reocr", user["username"], body.dpi)
    return {"ok": True, "job_id": job_id}


@router.post("/upload", dependencies=[Depends(require_upload)])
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
