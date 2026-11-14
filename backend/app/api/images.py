import io
import mimetypes
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.api.actions import guarded
from app.api.auth import current_user, require_admin
from app.services import image_hold

router = APIRouter(prefix="/api/images")

THUMBNAIL_MAX_WIDTH = 480
CACHE_HEADER = {"Cache-Control": "private, max-age=3600"}


class PathsBody(BaseModel):
    paths: List[str] = []
    all: bool = False  # only used by "OK": send every waiting image


def held_image_or_404(path: str, status: str) -> str:
    real = guarded(image_hold.safe_image_path, path, status)
    if real is None:
        raise HTTPException(404, "image not found in that folder")
    return real


@router.get("", dependencies=[Depends(current_user)])
def list_held_images(status: str = "waiting", q: str = "", limit: int = 24, offset: int = 0):
    return guarded(image_hold.list_images, status, q, min(limit, 200), offset)


@router.get("/thumbnail", dependencies=[Depends(current_user)])
def thumbnail(path: str, status: str = "waiting", width: int = 240):
    from PIL import Image  # Pillow is only needed here

    real = held_image_or_404(path, status)
    try:
        with Image.open(real) as image:
            image = image.convert("RGB")
            image.thumbnail((min(width, THUMBNAIL_MAX_WIDTH), THUMBNAIL_MAX_WIDTH * 2))
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=80)
    except Exception:
        raise HTTPException(415, "this file could not be read as an image")
    return Response(buffer.getvalue(), media_type="image/jpeg", headers=CACHE_HEADER)


@router.get("/file", dependencies=[Depends(current_user)])
def full_image(path: str, status: str = "waiting"):
    real = held_image_or_404(path, status)
    return FileResponse(real, media_type=mimetypes.guess_type(real)[0] or "application/octet-stream",
                        content_disposition_type="inline", headers=CACHE_HEADER)


@router.post("/ok")
def mark_ok(body: PathsBody, user: dict = Depends(require_admin)):
    """OK: send these images (or all waiting ones) on to the pipeline."""
    paths = image_hold.all_image_paths("waiting") if body.all else body.paths
    return guarded(image_hold.release, paths, user["username"])


@router.post("/not-ok")
def mark_not_ok(body: PathsBody, user: dict = Depends(require_admin)):
    """Not OK: set these images aside in the images_rejected folder."""
    return guarded(image_hold.reject, body.paths, user["username"])


@router.post("/put-back")
def put_back(body: PathsBody, user: dict = Depends(require_admin)):
    return guarded(image_hold.restore, body.paths, user["username"])
