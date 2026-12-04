"""Identical petitions are not kept in the database or the review list: the uploaded file is copied to a separate folder
outside it (on the Windows drive: F:\Lawyer Ai\data\template-duplicates) and the build is discarded. Nothing is deleted
for good, so the lawyer can still open the file in File Explorer. Archiving never raises: if the folder cannot be written the
build simply stays blocked as before."""
import uuid
import logging
import os
import shutil
from datetime import date
from pathlib import Path

from app.petition.builder import source_storage

log = logging.getLogger(__name__)
DEFAULT_DIR = "/data/template-duplicates"  # ${DATA_DIR}:/data in docker-compose, i.e. F:\Lawyer Ai\data\template-duplicates


def folder() -> Path:
    return Path(os.environ.get("BUILDER_DUPLICATES_DIR") or DEFAULT_DIR)


def archive(source_path: str, build_id: uuid.UUID, original_name: str, reason: str) -> bool:
    """Copies the stored petition into <folder>/<today>/ and returns True when the copy is safely there."""
    try:
        source = source_storage._absolute(source_path)  # noqa: SLF001 - the storage module owns the path rules
        target_dir = folder() / date.today().isoformat()
        target_dir.mkdir(parents=True, exist_ok=True)
        safe_name = "".join(c for c in Path(original_name).stem if c.isalnum() or c in " _-")[:80].strip() or "petition"
        target = target_dir / f"{reason}-build{build_id}-{safe_name}{source.suffix}"
        shutil.copyfile(source, target)
        return target.exists() and target.stat().st_size == source.stat().st_size
    except (OSError, ValueError) as exc:
        log.warning("template build %s: could not archive the duplicate: %s", build_id, type(exc).__name__)
        return False
