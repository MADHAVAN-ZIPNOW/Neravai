"""Standalone image files (photos of people, ID cards, ...) must never reach the vector DB by accident.

The pipeline parks every one of them in data/images instead of processing it. A person looks at them in the
dashboard's Images tab and decides each one:
  OK      -> approved and moved into incoming/, so the pipeline processes it
  Not OK  -> set aside in data/images_rejected (nothing is deleted; delete that folder's files when sure)
"""
import os
import shutil
from typing import List, Optional, Set

from app.core.fsutil import data_dir
from app.core.redis_client import get_redis
from app.db.connection import db
from app.db.jobs_repo import audit
from app.services.job_actions import ActionError

HOLD_FOLDER = "images"  # waiting for a decision
REJECT_FOLDER = "images_rejected"  # decided Not OK
STATUS_FOLDERS = {"waiting": HOLD_FOLDER, "rejected": REJECT_FOLDER}
APPROVED_KEY = "images:approved"  # sha256 of every image a person sent on to the pipeline
HELD_KEY = "images:held"  # every relative path ever held: deleting a file must not make the bulk loader re-add it
MAX_PER_REQUEST = 500


def folder_for(status: str) -> str:
    folder = STATUS_FOLDERS.get(status)
    if folder is None:
        raise ActionError("status must be 'waiting' or 'rejected'", 400)
    return folder


def is_approved(file_hash: str) -> bool:
    return bool(get_redis().sismember(APPROVED_KEY, file_hash))


def remember_held(rel_path: str) -> None:
    get_redis().sadd(HELD_KEY, rel_path.replace("\\", "/"))


def held_paths_ever() -> Set[str]:
    return {item.decode("utf-8") for item in get_redis().smembers(HELD_KEY)}


def safe_image_path(rel_path: str, status: str = "waiting") -> Optional[str]:
    """The real path of a held image, only if it exists inside its folder (never an arbitrary file)."""
    root = os.path.realpath(data_dir(folder_for(status)))
    real = os.path.realpath(os.path.join(root, rel_path))
    if os.path.commonpath([root, real]) != root or not os.path.isfile(real):
        return None
    return real


def all_image_paths(status: str = "waiting") -> List[str]:
    root = data_dir(folder_for(status))
    return sorted(os.path.relpath(os.path.join(folder, name), root).replace("\\", "/")
                  for folder, _dirs, names in os.walk(root) for name in names)


def list_images(status: str = "waiting", query: str = "", limit: int = 24, offset: int = 0) -> dict:
    root = data_dir(folder_for(status))
    in_folder = all_image_paths(status)
    other = "rejected" if status == "waiting" else "waiting"
    counts = {status: len(in_folder), other: len(all_image_paths(other))}
    matching = [rel for rel in in_folder if query.lower() in rel.lower()]
    items = []
    for rel in matching[offset:offset + limit]:
        stat = os.stat(os.path.join(root, rel))
        items.append({"path": rel, "name": os.path.basename(rel), "size_bytes": stat.st_size, "modified": stat.st_mtime})
    host_folder = os.environ.get("DATA_DIR", "data") + "\\" + folder_for(status)
    return {"items": items, "total": len(matching), "folder": host_folder, **counts}


def move_images(rel_paths: List[str], from_status: str, to_folder: str) -> tuple:
    sent, missing = [], []
    for rel in rel_paths:
        source = safe_image_path(rel, from_status)
        if source is None:
            missing.append(rel)  # deleted meanwhile, or not in that folder
            continue
        target = os.path.join(data_dir(to_folder), rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(source, target)
        sent.append(rel)
    return sent, missing


def check_batch(rel_paths: List[str]) -> None:
    if len(rel_paths) > MAX_PER_REQUEST:
        raise ActionError(f"at most {MAX_PER_REQUEST} images at a time", 400)


def record(actor: str, action: str, sent: list, missing: list) -> dict:
    with db() as conn:
        audit(conn, actor, action, "images", {"count": len(sent), "missing": len(missing)})
    return {"done": len(sent), "missing": len(missing)}


def release(rel_paths: List[str], actor: str) -> dict:
    """OK: approve the images' content, then move them into incoming/ for the pipeline."""
    from app.pipeline.intake_stage import sha256_file  # imported here: the pipeline imports this module too

    check_batch(rel_paths)
    for rel in rel_paths:
        source = safe_image_path(rel, "waiting")
        if source is not None:
            get_redis().sadd(APPROVED_KEY, sha256_file(source))
    sent, missing = move_images(rel_paths, "waiting", "incoming")
    return record(actor, "images_ok", sent, missing)


def reject(rel_paths: List[str], actor: str) -> dict:
    """Not OK: set the images aside in images_rejected (kept, not deleted)."""
    check_batch(rel_paths)
    sent, missing = move_images(rel_paths, "waiting", REJECT_FOLDER)
    return record(actor, "images_not_ok", sent, missing)


def restore(rel_paths: List[str], actor: str) -> dict:
    """Put images that were set aside back in the waiting folder."""
    check_batch(rel_paths)
    sent, missing = move_images(rel_paths, "rejected", HOLD_FOLDER)
    return record(actor, "images_put_back", sent, missing)
