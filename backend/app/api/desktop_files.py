"""Desktop app helper: POST /api/desktop/rank-files picks the best matching files from a list of file NAMES (never contents)."""
from typing import List, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.services.file_finder import claude_ranker, rank

router = APIRouter(prefix="/api/desktop", tags=["desktop"])


class FileEntry(BaseModel):
    name: str = Field(..., max_length=260)
    folder: str = Field("", max_length=500)
    modified: str = Field("", max_length=40)


class RankRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    files: List[FileEntry] = Field(..., max_length=300)


class RankResponse(BaseModel):
    order: List[int] = Field(..., description="indexes into the request's files, best first")
    source: Literal["model", "keywords"]


@router.post("/rank-files", response_model=RankResponse)
def rank_files(request: RankRequest, _user: dict = Depends(current_user)) -> RankResponse:
    result = rank(request.query, [f.model_dump() for f in request.files], claude_ranker())
    return RankResponse(order=result["order"], source=result["source"])  # type: ignore[arg-type]
