"""The archive: file copies that Start fresh set aside. An admin can add any of them back into the pipeline."""
import os
import re
import shutil
import time
from typing import Dict, List

from app.core.fsutil import data_dir
from app.db.connection import db
from app.db.jobs_repo import audit
from app.services.job_actions import ActionError
from app.services.pipeline_control import source_file_set

ARCHIVE_FOLDER = "_archive"
BATCH_NAME_RE = re.compile(r"^\d{8}-\d{6}$")  # the time Start fresh ran, e.g. 20261105-120000
LISTED_FOLDERS = ("processed", "failed", "quarantine", "images", "images_rejected")  # converted work PDFs are not files to re-add
MAX_LISTED = 500
MAX_RESTORE = 5000


def batch_root(batch: str) -> str:
    if not BATCH_NAME_RE.match(batch):
        raise ActionError("unknown archive batch", 400)
    root = os.path.join(data_dir(ARCHIVE_FOLDER), batch)
    if not os.path.isdir(root):
        raise ActionError("that archive batch no longer exists", 404)
    return root


def archived_paths(batch: str) -> List[str]:
    """Every archived file as 'folder/relative/path' (the folder it was in when Start fresh ran)."""
    root = batch_root(batch)
    found = []
    for folder in LISTED_FOLDERS:
        base = os.path.join(root, folder)
        for current, _dirs, names in os.walk(base):
            found.extend(os.path.relpath(os.path.join(current, name), root).replace("\\", "/") for name in names)
    return sorted(found)


def list_batches() -> List[dict]:
    archive = data_dir(ARCHIVE_FOLDER)
    names = sorted((n for n in os.listdir(archive) if BATCH_NAME_RE.match(n)), reverse=True) if os.path.isdir(archive) else []
    batches = []
    for name in names:
        by_folder: Dict[str, int] = {}
        for path in archived_paths(name):
            folder = path.split("/", 1)[0]
            by_folder[folder] = by_folder.get(folder, 0) + 1
        batches.append({"name": name, "files": sum(by_folder.values()), "by_folder": by_folder})
    return batches


def name_inside_folder(path: str) -> str:
    """'processed/a/b.pdf' -> 'a/b.pdf': where the file sits relative to the pipeline folder it came from."""
    return path.split("/", 1)[1] if "/" in path else path


def matching_paths(batch: str, folder: str = "", only_missing: bool = False, query: str = "") -> List[dict]:
    """Archived files that pass the filters. `in_source` says whether a later Run would load the file again anyway."""
    in_source = source_file_set()
    matches = []
    for path in archived_paths(batch):
        if folder and not path.startswith(folder + "/"):
            continue
        if query.lower() not in path.lower():
            continue
        present = name_inside_folder(path) in in_source
        if only_missing and present:
            continue
        matches.append({"path": path, "in_source": present})
    return matches


def list_files(batch: str, folder: str, only_missing: bool, query: str, limit: int) -> dict:
    matches = matching_paths(batch, folder, only_missing, query)
    root = batch_root(batch)
    items = []
    for match in matches[:min(limit, MAX_LISTED)]:
        path = match["path"]
        items.append({**match, "name": os.path.basename(path), "folder": path.split("/", 1)[0],
                      "size_bytes": os.path.getsize(os.path.join(root, path))})
    return {"items": items, "total": len(matches)}


def safe_archived_file(root: str, path: str):
    real_root = os.path.realpath(root)
    real = os.path.realpath(os.path.join(real_root, path))
    if os.path.commonpath([real_root, real]) != real_root or not os.path.isfile(real):
        return None
    return real


def unique_target(rel_path: str) -> str:
    target = os.path.join(data_dir("incoming"), rel_path)
    if os.path.exists(target):
        stem, extension = os.path.splitext(target)
        target = f"{stem}__{int(time.time() * 1000)}{extension}"
    return target


def restore(batch: str, paths: List[str], actor: str) -> dict:
    """Add archived files back into the pipeline: move each into incoming/, where the watcher picks it up."""
    if len(paths) > MAX_RESTORE:
        raise ActionError(f"at most {MAX_RESTORE} files at a time", 400)
    root = batch_root(batch)
    restored, missing = 0, 0
    for path in paths:
        source = safe_archived_file(root, path)
        if source is None or path.split("/", 1)[0] not in LISTED_FOLDERS:
            missing += 1
            continue
        target = unique_target(name_inside_folder(path))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(source, target)
        restored += 1
    with db() as conn:
        audit(conn, actor, "archive_restore", f"archive:{batch}", {"restored": restored, "missing": missing})
    return {"restored": restored, "missing": missing}
