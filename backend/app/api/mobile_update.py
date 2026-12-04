"""In-app updates for the Lawyer AI Android app.

- GET /api/mobile/latest  what the newest published app is ({"available": false} when nothing is published yet);
- GET /api/mobile/apk     the APK file itself.

Both are open (no login): the app checks for an update before and after sign-in, and the APK holds no secret. The files live in
MOBILE_RELEASES_DIR (default /data/mobile, on the host DATA_DIR\\mobile): `latest.json` and `app.apk`, written by
scripts/publish_mobile_apk.ps1. Publishing a new version is therefore only copying two files; no restart and no new deploy.
"""
import json
import os
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

router = APIRouter(prefix="/api/mobile", tags=["mobile"])
APK_MIME = "application/vnd.android.package-archive"


def releases_dir() -> Path:
    return Path(os.environ.get("MOBILE_RELEASES_DIR", "/data/mobile"))


def read_manifest() -> dict:
    """The published release, or {"available": False} when none is published or the manifest cannot be used."""
    manifest, apk = releases_dir() / "latest.json", releases_dir() / "app.apk"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))  # -sig: Windows PowerShell writes a byte-order mark
        if not apk.is_file() or not isinstance(data.get("versionCode"), int):
            return {"available": False}
    except (OSError, ValueError):
        return {"available": False}
    return {
        "available": True,
        "versionName": str(data.get("versionName", "")),
        "versionCode": data["versionCode"],
        "notes": str(data.get("notes", "")),
        "mandatory": bool(data.get("mandatory", False)),
        "sizeBytes": apk.stat().st_size,
        "apkPath": "/api/mobile/apk",
    }


@router.get("/latest", summary="Get latest mobile release", description="Returns the newest published Android app release (version name and code, notes, mandatory flag, size, APK path), or available false when nothing is published. Public: no login is needed.")
def latest() -> JSONResponse:
    return JSONResponse(read_manifest(), headers={"Cache-Control": "no-store"})


@router.get("/apk", summary="Download mobile app APK", description="Downloads the published Android APK file. Public: no login is needed. Answers 404 when no app version is published.", responses={404: {"description": "No app version is published"}})
def apk() -> FileResponse:
    path = releases_dir() / "app.apk"
    if not read_manifest()["available"]:
        return JSONResponse({"detail": "No app version is published"}, status_code=404)  # type: ignore[return-value]
    return FileResponse(path, media_type=APK_MIME, filename="lawyer-ai.apk", headers={"Cache-Control": "no-store"})


# ---- the app's screens ------------------------------------------------------------------------------------------------------------------------
# The Android app is a thin shell around web pages served from here (MOBILE_RELEASES_DIR/ui, copied by scripts/publish_mobile_ui.ps1), so a change to
# a screen reaches every phone as soon as the files are copied: no APK to build or install. The pages hold no secret; they are open like the APK.
UI_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".svg": "image/svg+xml"}


@router.get("/ui", summary="Redirect to mobile app screens", description="Redirects to the mobile app's web screen entry page (/api/mobile/ui/index.html). Public: no login is needed.")
def ui_root() -> RedirectResponse:
    return RedirectResponse("/api/mobile/ui/index.html")


@router.get("/ui/{path:path}", summary="Serve mobile app screen file", description="Serves one static file of the mobile app's web screens from the published ui folder; a directory serves its index.html. Public: no login is needed. Answers 404 when the file is missing or the path escapes the folder.", responses={404: {"description": "Not found"}})
def ui_file(path: str):
    root = (releases_dir() / "ui").resolve()
    target = (root / (path or "index.html")).resolve()
    if target != root and root not in target.parents:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return FileResponse(target, media_type=UI_TYPES.get(target.suffix.lower()), headers={"Cache-Control": "no-cache"})
