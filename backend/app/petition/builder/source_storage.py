"""Private local storage for an uploaded petition while its build is open. The path is built only from the build's
number and a fixed extension, never from the uploaded file name. The file is deleted when the build is saved or
discarded, so a client's petition is not kept longer than the review needs."""
import uuid
import os
import shutil
from pathlib import Path
from typing import Optional

from app.petition.builder.convert import image_extension

DEFAULT_ROOT = "/var/legal_app/storage/builds"
# Every extension a stored petition can have; a picture keeps its real extension (png, jpg, tif, bmp, webp).
EXTENSIONS = ("pdf", "docx", "doc", "rtf", "odt", "txt", "png", "jpg", "tif", "bmp", "webp")
KIND_EXTENSIONS = {"pdf": "pdf", "docx": "docx", "doc": "doc", "rtf": "rtf", "odt": "odt", "txt": "txt"}
PRIVATE_DIR, PRIVATE_FILE = 0o700, 0o600


class SourceMissing(Exception):
    """The stored petition is gone (already deleted)."""


def extension_for(kind: str, data: bytes = b"") -> str:
    """The stored extension for a kind returned by detect_kind. A picture's extension comes from its own bytes."""
    if kind == "image":
        extension = image_extension(data)
        if extension is None:
            raise ValueError("not a picture")
        return extension
    if kind not in KIND_EXTENSIONS:
        raise ValueError("unknown kind")
    return KIND_EXTENSIONS[kind]


def root() -> Path:
    return Path(os.environ.get("BUILDER_STORAGE_ROOT") or DEFAULT_ROOT)


def relative_path(build_id: uuid.UUID, extension: str) -> str:
    if extension not in EXTENSIONS or not isinstance(build_id, uuid.UUID):
        raise ValueError("invalid build or extension")
    return f"{root().name}/{build_id}/source.{extension}"


def _is_folder_name(name: str) -> bool:
    """A build folder is named by the build's UUID; folders of builds made before the UUID change are named by a number."""
    if name.isdigit():
        return True
    try:
        return str(uuid.UUID(name)) == name
    except ValueError:
        return False


def _as_id(name: str) -> Optional[uuid.UUID]:
    try:
        return uuid.UUID(name)
    except ValueError:
        return None


def _absolute(relative: str) -> Path:
    parts = relative.split("/")
    if len(parts) != 3 or parts[0] != root().name or not _is_folder_name(parts[1]) or parts[2] not in [f"source.{e}" for e in EXTENSIONS]:
        raise ValueError("invalid stored path")
    path = (root() / parts[1] / parts[2]).resolve()
    if root().resolve() not in path.parents:
        raise ValueError("path leaves the storage folder")
    return path


def write(build_id: uuid.UUID, extension: str, data: bytes) -> str:
    """`extension` may be a stored extension ('docx', 'png') or a kind from detect_kind ('image'); both are accepted."""
    relative = relative_path(build_id, extension if extension in EXTENSIONS else extension_for(extension, data))
    path = _absolute(relative)
    path.parent.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIR)
    path.write_bytes(data)
    os.chmod(path, PRIVATE_FILE)
    return relative


def read(relative: str) -> bytes:
    path = _absolute(relative)
    if not path.is_file():
        raise SourceMissing(relative)
    return path.read_bytes()


def delete(relative: str | None) -> None:
    """Removes the file and its folder. Never raises: a missing file is already the wanted state."""
    if not relative:
        return
    try:
        path = _absolute(relative)
        path.unlink(missing_ok=True)
        path.parent.rmdir()
    except (OSError, ValueError):
        pass


def purge_orphans(keep_build_ids: set[uuid.UUID]) -> int:
    """Removes the folder of every build that is not in keep_build_ids (saved, discarded or long gone): whatever the status
    says, an uploaded petition must not stay on disk once nobody needs it. Only folders named by a build number are touched.
    Returns how many folders were removed."""
    removed = 0
    if not root().is_dir():
        return 0
    for folder in root().iterdir():
        if folder.is_dir() and _is_folder_name(folder.name) and _as_id(folder.name) not in keep_build_ids:
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def purge_orphan_zips(keep_batch_ids: set[uuid.UUID]) -> int:
    """Removes stored ZIPs whose batch is not waiting to be unpacked any more."""
    removed = 0
    zips = root() / "zips"
    if not zips.is_dir():
        return 0
    for item in zips.iterdir():
        if item.is_file() and item.suffix == ".zip" and _is_folder_name(item.stem) and _as_id(item.stem) not in keep_batch_ids:
            item.unlink(missing_ok=True)
            removed += 1
    return removed
