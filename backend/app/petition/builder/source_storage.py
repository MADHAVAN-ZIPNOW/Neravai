"""Private local storage for an uploaded petition while its build is open. The path is built only from the build's
number and a fixed extension, never from the uploaded file name. The file is deleted when the build is saved or
discarded, so a client's petition is not kept longer than the review needs."""
import os
from pathlib import Path

DEFAULT_ROOT = "/var/legal_app/storage/builds"
EXTENSIONS = ("pdf", "docx")
PRIVATE_DIR, PRIVATE_FILE = 0o700, 0o600


class SourceMissing(Exception):
    """The stored petition is gone (already deleted)."""


def root() -> Path:
    return Path(os.environ.get("BUILDER_STORAGE_ROOT") or DEFAULT_ROOT)


def relative_path(build_id: int, extension: str) -> str:
    if extension not in EXTENSIONS or not isinstance(build_id, int) or build_id < 1:
        raise ValueError("invalid build or extension")
    return f"{root().name}/{build_id}/source.{extension}"


def _absolute(relative: str) -> Path:
    parts = relative.split("/")
    if len(parts) != 3 or parts[0] != root().name or not parts[1].isdigit() or parts[2] not in [f"source.{e}" for e in EXTENSIONS]:
        raise ValueError("invalid stored path")
    path = (root() / parts[1] / parts[2]).resolve()
    if root().resolve() not in path.parents:
        raise ValueError("path leaves the storage folder")
    return path


def write(build_id: int, extension: str, data: bytes) -> str:
    relative = relative_path(build_id, extension)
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
