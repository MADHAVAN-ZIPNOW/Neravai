from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.actions import guarded
from app.api.auth import current_user, require_admin
from app.services import fresh_start, pipeline_control

router = APIRouter(prefix="/api/pipeline")


class LoadBatchBody(BaseModel):
    count: int = pipeline_control.BATCH_DEFAULT


class RunBody(BaseModel):
    batch_size: int = pipeline_control.BATCH_DEFAULT  # how many unprocessed files this run loads


class StartFreshBody(BaseModel):
    confirm: str = ""  # must be the phrase START FRESH


@router.get("/backlog", dependencies=[Depends(current_user)], summary="Get pipeline backlog", description="Returns the backlog of source files not yet loaded and the pipeline's current state. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401.", responses={401: {"description": "Invalid credentials"}})
def get_backlog():
    return pipeline_control.backlog()


@router.get("/fresh-start/preview", dependencies=[Depends(require_admin)], summary="Preview fresh start", description="Shows what Start fresh would remove and move and whether it can run right now; changes nothing. Admin only; a wrong login answers 401 and a non-admin account answers 403.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}})
def fresh_start_preview():
    """What Start fresh would remove and move, and whether it can run right now. Changes nothing."""
    return fresh_start.preview()


@router.post("/fresh-start", summary="Start pipeline from scratch", description="Empties the vector DB and the pipeline's records and archives its files. The body's confirm must be the phrase START FRESH. Admin only; a wrong login answers 401 and a non-admin account answers 403. A wrong phrase answers 400 and a blocked state answers 409.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}, 400: {"description": "Confirmation phrase missing or wrong"}, 409: {"description": "Start fresh is blocked right now"}})
def start_fresh(body: StartFreshBody, user: dict = Depends(require_admin)):
    """Empty the vector DB and the pipeline's records; archive its files. Needs the typed confirmation phrase."""
    return guarded(fresh_start.start_fresh, body.confirm, user["username"])


@router.post("/run", summary="Run the pipeline", description="The one Run button: resumes stuck jobs, re-runs flagged documents, then loads batch_size more files. Admin only; a wrong login answers 401 and a non-admin account answers 403.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}})
def run(body: RunBody, user: dict = Depends(require_admin)):
    """The one Run button: resume stuck jobs, re-run flagged documents, then load `batch_size` more files."""
    return guarded(pipeline_control.run_pipeline, user["username"], body.batch_size)


@router.post("/resume", summary="Resume parked jobs", description="Resumes jobs that were parked and returns how many were resumed. Admin only; a wrong login answers 401 and a non-admin account answers 403.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}})
def resume(user: dict = Depends(require_admin)):
    return {"resumed": guarded(pipeline_control.resume_parked, user["username"])}


@router.post("/load-batch", summary="Load a batch of files", description="Copies count more unprocessed source files into the incoming folder. Admin only; a wrong login answers 401 and a non-admin account answers 403. Answers 503 if the source folder is not mounted and 409 if jobs are unfinished or the previous batch is still copying.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}, 503: {"description": "The source folder is not mounted"}, 409: {"description": "Jobs unfinished or previous batch still copying"}})
def load_batch(body: LoadBatchBody, user: dict = Depends(require_admin)):
    return guarded(pipeline_control.load_batch, body.count, user["username"])
