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
from fastapi.responses import FileResponse, JSONResponse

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


@router.get("/latest")
def latest() -> JSONResponse:
    return JSONResponse(read_manifest(), headers={"Cache-Control": "no-store"})


@router.get("/apk")
def apk() -> FileResponse:
    path = releases_dir() / "app.apk"
    if not read_manifest()["available"]:
        return JSONResponse({"detail": "No app version is published"}, status_code=404)  # type: ignore[return-value]
    return FileResponse(path, media_type=APK_MIME, filename="lawyer-ai.apk", headers={"Cache-Control": "no-store"})
