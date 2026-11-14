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


@router.get("/backlog", dependencies=[Depends(current_user)])
def get_backlog():
    return pipeline_control.backlog()


@router.get("/fresh-start/preview", dependencies=[Depends(require_admin)])
def fresh_start_preview():
    """What Start fresh would remove and move, and whether it can run right now. Changes nothing."""
    return fresh_start.preview()


@router.post("/fresh-start")
def start_fresh(body: StartFreshBody, user: dict = Depends(require_admin)):
    """Empty the vector DB and the pipeline's records; archive its files. Needs the typed confirmation phrase."""
    return guarded(fresh_start.start_fresh, body.confirm, user["username"])


@router.post("/run")
def run(body: RunBody, user: dict = Depends(require_admin)):
    """The one Run button: resume stuck jobs, re-run flagged documents, then load `batch_size` more files."""
    return guarded(pipeline_control.run_pipeline, user["username"], body.batch_size)


@router.post("/resume")
def resume(user: dict = Depends(require_admin)):
    return {"resumed": guarded(pipeline_control.resume_parked, user["username"])}


@router.post("/load-batch")
def load_batch(body: LoadBatchBody, user: dict = Depends(require_admin)):
    return guarded(pipeline_control.load_batch, body.count, user["username"])
