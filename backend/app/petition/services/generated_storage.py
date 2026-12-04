"""Private local storage for generated DOCX drafts: <root>/<case_id>/<document_id>.docx.
Only the relative path (generated/<case_id>/<document_id>.docx) is stored in the database."""
import uuid
import os
import re
import tempfile
from pathlib import Path
from typing import Optional

from app.petition.core.ai_settings import generated_storage_root
from app.petition.services.local_template_storage import (PRIVATE_DIR, PRIVATE_FILE, InvalidTemplatePath, StorageError,
                                                 TemplateFileMissing)

RELATIVE_RE = re.compile(r"^(?P<root>[A-Za-z0-9_-]+)/(?P<case>[0-9a-f-]{36}|[0-9]{1,18})/(?P<doc>[0-9a-f-]{36}|[0-9]{1,18})\.(?P<ext>docx|pdf)$")


class GeneratedStorage:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root is not None else generated_storage_root()

    def relative_path(self, case_id: uuid.UUID, document_id: uuid.UUID) -> str:
        """Built from two UUIDs only; no user text can reach a path. (Paths of files made before the UUID change contain
        numbers; validate_path still accepts them.)"""
        if not isinstance(case_id, uuid.UUID) or not isinstance(document_id, uuid.UUID):
            raise InvalidTemplatePath("case and document ids must be UUIDs")
        return f"{self.root.name}/{case_id}/{document_id}.docx"

    def validate_path(self, path: object) -> Path:
        if not isinstance(path, str) or not path or len(path) > 200:
            raise InvalidTemplatePath("path is empty or too long")
        match = RELATIVE_RE.match(path)
        if match is None or match.group("root") != self.root.name:
            raise InvalidTemplatePath("path is not in the generated-file format")
        resolved = (self.root.parent / path).resolve()
        if not resolved.is_relative_to(self.root.resolve()):
            raise InvalidTemplatePath("path resolves outside the storage root")
        return resolved

    def write(self, case_id: uuid.UUID, document_id: uuid.UUID, data: bytes) -> str:
        """Stores the DOCX. Returns the relative path to keep in the database."""
        relative = self.relative_path(case_id, document_id)
        self._store(relative, data)
        return relative

    def pdf_relative(self, docx_relative: str) -> str:
        """generated/<case>/<id>.docx -> generated/<case>/<id>.pdf (the DOCX path is checked first)."""
        self.validate_path(docx_relative)
        if not docx_relative.endswith(".docx"):
            raise InvalidTemplatePath("not a DOCX path")
        return docx_relative[:-len(".docx")] + ".pdf"

    def write_pdf(self, docx_relative: str, data: bytes) -> Path:
        relative = self.pdf_relative(docx_relative)
        self._store(relative, data)
        return self.validate_path(relative)

    def existing_pdf(self, docx_relative: str) -> Optional[Path]:
        path = self.validate_path(self.pdf_relative(docx_relative))
        return path if path.is_file() else None

    def _store(self, relative: str, data: bytes) -> None:
        """Atomic: written to a private temp file, then moved into place."""
        target = self.validate_path(relative)
        try:
            target.parent.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
            os.chmod(target.parent, PRIVATE_DIR)
            fd, temp = tempfile.mkstemp(dir=target.parent, suffix=".part")
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
            os.chmod(target, PRIVATE_FILE)
        except OSError as exc:
            raise StorageError("could not write the generated document") from exc

    def path_for(self, relative: Optional[str]) -> Path:
        if not relative:
            raise TemplateFileMissing("document has no stored file")
        path = self.validate_path(relative)
        if not path.is_file():
            raise TemplateFileMissing("document file is not on disk")
        return path

    def delete(self, relative: str) -> None:
        """Best effort clean-up after a failed save; never raises."""
        try:
            self.validate_path(relative).unlink(missing_ok=True)
            if relative.endswith(".docx"):  # a PDF made from it goes too
                self.validate_path(self.pdf_relative(relative)).unlink(missing_ok=True)
        except (OSError, InvalidTemplatePath):
            pass
