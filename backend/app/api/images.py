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


@router.get("", dependencies=[Depends(current_user)], summary="List held images", description="Lists images held for review, filtered by status (waiting or rejected) and a search text q, with limit (capped at 200) and offset paging. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401. An unknown status answers 400.", responses={401: {"description": "Invalid credentials"}, 400: {"description": "status must be waiting or rejected"}})
def list_held_images(status: str = "waiting", q: str = "", limit: int = 24, offset: int = 0):
    return guarded(image_hold.list_images, status, q, min(limit, 200), offset)


@router.get("/thumbnail", dependencies=[Depends(current_user)], summary="Get image thumbnail", description="Returns a JPEG thumbnail of one held image, given its path and status; width is capped at 480. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401. Answers 404 if the image is not in that folder and 415 if the file cannot be read as an image.", responses={401: {"description": "Invalid credentials"}, 404: {"description": "Image not found in that folder"}, 415: {"description": "This file could not be read as an image"}})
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


@router.get("/file", dependencies=[Depends(current_user)], summary="Get full-size image", description="Returns the original held image file inline, given its path and status. Any signed-in user (HTTP Basic credentials); a missing or wrong login answers 401. Answers 404 if the image is not in that folder.", responses={401: {"description": "Invalid credentials"}, 404: {"description": "Image not found in that folder"}})
def full_image(path: str, status: str = "waiting"):
    real = held_image_or_404(path, status)
    return FileResponse(real, media_type=mimetypes.guess_type(real)[0] or "application/octet-stream",
                        content_disposition_type="inline", headers=CACHE_HEADER)


@router.post("/ok", summary="Approve held images", description="OK: sends the given image paths, or every waiting image when all is true, on to the pipeline. Admin only; a wrong login answers 401 and a non-admin account answers 403. Too many images in one request answers 400.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}, 400: {"description": "Too many images in one request"}})
def mark_ok(body: PathsBody, user: dict = Depends(require_admin)):
    """OK: send these images (or all waiting ones) on to the pipeline."""
    paths = image_hold.all_image_paths("waiting") if body.all else body.paths
    return guarded(image_hold.release, paths, user["username"])


@router.post("/not-ok", summary="Reject held images", description="Not OK: sets the given image paths aside in the images_rejected folder. Admin only; a wrong login answers 401 and a non-admin account answers 403. Too many images in one request answers 400.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}, 400: {"description": "Too many images in one request"}})
def mark_not_ok(body: PathsBody, user: dict = Depends(require_admin)):
    """Not OK: set these images aside in the images_rejected folder."""
    return guarded(image_hold.reject, body.paths, user["username"])


@router.post("/put-back", summary="Restore rejected images", description="Puts the given rejected image paths back into the waiting folder. Admin only; a wrong login answers 401 and a non-admin account answers 403. Too many images in one request answers 400.", responses={401: {"description": "Invalid credentials"}, 403: {"description": "The account is not an admin"}, 400: {"description": "Too many images in one request"}})
def put_back(body: PathsBody, user: dict = Depends(require_admin)):
    return guarded(image_hold.restore, body.paths, user["username"])
