import os
import shutil
import time

from app.core.config import settings

DATA_FOLDERS = ("incoming", "processing", "processed", "failed", "quarantine", "images", "images_rejected")


def data_dir(name: str) -> str:
    return os.path.join(settings.data_root, name)


def ensure_data_dirs() -> None:
    for name in DATA_FOLDERS:
        os.makedirs(data_dir(name), exist_ok=True)


def move_unique(src: str, destination: str, rel_path: str) -> str:
    """Move src to <data>/<destination>/<rel_path>, never overwriting an existing file."""
    target = os.path.join(data_dir(destination), rel_path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.exists(target):
        base, ext = os.path.splitext(target)
        target = f"{base}__{int(time.time() * 1000)}{ext}"
    shutil.move(src, target)
    return target


def prune_empty_dirs(root: str) -> None:
    for folder, _dirs, _files in os.walk(root, topdown=False):
        if folder != root and os.path.basename(folder) != ".work":
            try:
                os.rmdir(folder)
            except OSError:
                pass
