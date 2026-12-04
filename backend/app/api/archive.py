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


@router.get("", dependencies=[Depends(current_user)], summary="List archived batches",
    description=(
        "Lists each time Start fresh ran, with how many files it set aside. Any signed-in user may call it."
    ),
    responses={401: {"description": "Missing or invalid credentials."}})
def list_archive_batches():
    """Each time Start fresh ran, with how many files it set aside."""
    return {"batches": guarded(archive.list_batches)}


@router.get("/files", dependencies=[Depends(current_user)], summary="List files in an archive batch",
    description=(
        "Lists archived files of one batch, filtered by folder, only-missing flag and a search text, up to limit (default 200). Any signed-in user; an unknown batch gives 400 and a batch that no longer exists gives 404."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 400: {"description": "Unknown archive batch."}, 404: {"description": "The archive batch no longer exists."}})
def list_archive_files(batch: str, folder: str = "", only_missing: bool = False, q: str = "", limit: int = 200):
    return guarded(archive.list_files, batch, folder, only_missing, q, limit)


@router.post("/restore", summary="Restore archived files to pipeline",
    description=(
        "Adds archived files back into the pipeline by moving them into incoming/, either the listed paths or every file matching the filters when all is true. Admin only; an unknown batch or too many files gives 400 and a missing batch gives 404."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 400: {"description": "Unknown batch or too many files at once."}, 404: {"description": "The archive batch no longer exists."}})
def restore_to_pipeline(body: RestoreBody, user: dict = Depends(require_admin)):
    """Add archived files back into the pipeline (they are moved into incoming/)."""
    paths = body.paths
    if body.all:
        paths = [item["path"] for item in guarded(archive.matching_paths, body.batch, body.folder, body.only_missing, body.q)]
    return guarded(archive.restore, body.batch, paths, user["username"])
