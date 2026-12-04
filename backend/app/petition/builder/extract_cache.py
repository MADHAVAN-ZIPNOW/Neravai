"""A short-lived copy of what was read from an uploaded petition, so the batch comparison can rebuild a template without
reading the file again (a 150 MB scan would need OCR twice). It sits next to the uploaded file in the same private folder
and is deleted with it, when the build is saved or discarded. Paths come from the build number only."""
import uuid
import json
import os
from pathlib import Path
from typing import Optional

from app.petition.builder import source_storage
from app.petition.builder.model import ExtractedDocument, Para

FILE_NAME = "extracted.json"


def _path(build_id: uuid.UUID) -> Path:
    if not isinstance(build_id, uuid.UUID):
        raise ValueError("invalid build")
    return source_storage.root() / str(build_id) / FILE_NAME


def save(build_id: uuid.UUID, document: ExtractedDocument) -> None:
    path = _path(build_id)
    path.parent.mkdir(parents=True, exist_ok=True, mode=source_storage.PRIVATE_DIR)
    payload = {"page_count": document.page_count, "method": document.method, "warnings": document.warnings,
               "paras": [[p.text, p.page, p.centered, p.table] for p in document.paras]}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.chmod(path, source_storage.PRIVATE_FILE)


def load(build_id: uuid.UUID) -> Optional[ExtractedDocument]:
    path = _path(build_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    paras = [Para(text, page, centered, table) for text, page, centered, table in data["paras"]]
    return ExtractedDocument(paras, data["page_count"], data["method"], data["warnings"])


def delete(build_id: uuid.UUID) -> None:
    """Never raises: a missing file is already the wanted state. Call before source_storage.delete (it removes the folder)."""
    try:
        _path(build_id).unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
