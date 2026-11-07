from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.actions import guarded
from app.api.auth import current_user, require_admin
from app.services import archive

router = APIRouter(prefix="/api/archive")


class RestoreBody(BaseModel):
    batch: str
    paths: List[str] = []
    all: bool = False  # add every file that matches the filters below, not just `paths`
    folder: str = ""
    only_missing: bool = False
    q: str = ""


@router.get("", dependencies=[Depends(current_user)])
def list_archive_batches():
    """Each time Start fresh ran, with how many files it set aside."""
    return {"batches": guarded(archive.list_batches)}


@router.get("/files", dependencies=[Depends(current_user)])
def list_archive_files(batch: str, folder: str = "", only_missing: bool = False, q: str = "", limit: int = 200):
    return guarded(archive.list_files, batch, folder, only_missing, q, limit)


@router.post("/restore")
def restore_to_pipeline(body: RestoreBody, user: dict = Depends(require_admin)):
    """Add archived files back into the pipeline (they are moved into incoming/)."""
    paths = body.paths
    if body.all:
        paths = [item["path"] for item in guarded(archive.matching_paths, body.batch, body.folder, body.only_missing, body.q)]
    return guarded(archive.restore, body.batch, paths, user["username"])
