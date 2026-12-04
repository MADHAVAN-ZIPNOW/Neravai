"""Local-disk storage for template DOCX files.

Every path is built from a validated template name and version, never from user input. The database
stores only the relative path, e.g. templates/<name>/v1.2/<name>_v1.2.docx, which is relative to the parent
of TEMPLATE_STORAGE_ROOT (so the first path part is the root directory's own name).
"""
import uuid
import io
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import BinaryIO, Callable, Optional, Union

from app.petition.core.template_settings import template_storage_root

MAX_DOCX_BYTES = 10 * 1024 * 1024
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,119}$")
VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?$")
RELATIVE_RE = re.compile(r"^(?P<root>[A-Za-z0-9_-]+)/(?P<name>[a-z][a-z0-9_]{2,119})/v(?P<ver>\d+\.\d+(?:\.\d+)?)/"
                         r"(?P=name)_v(?P=ver)\.docx$")
PRIVATE_DIR, PRIVATE_FILE = 0o700, 0o600


class StorageError(Exception):
    """Local template storage failed."""


class InvalidTemplatePath(StorageError):
    """The path is malformed or points outside the storage root."""


class TemplateFileMissing(StorageError):
    """No file exists for this template."""


class DocxInvalid(StorageError):
    """The uploaded file is not an acceptable DOCX."""


def check_docx(data: bytes) -> None:
    """A DOCX is a zip holding word/document.xml. Damaged or macro-enabled files are refused."""
    if not data or len(data) > MAX_DOCX_BYTES:
        raise DocxInvalid(f"DOCX must be between 1 byte and {MAX_DOCX_BYTES // (1024 * 1024)} MB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names, damaged = set(archive.namelist()), archive.testzip()
    except zipfile.BadZipFile as exc:
        raise DocxInvalid("File is not a valid DOCX (bad zip)") from exc
    if "word/document.xml" not in names or "[Content_Types].xml" not in names:
        raise DocxInvalid("File is not a Word document (word/document.xml missing)")
    if damaged or any(n.lower().endswith("vbaproject.bin") for n in names):
        raise DocxInvalid("DOCX is damaged or contains macros")


def _read(file: Union[bytes, BinaryIO]) -> bytes:
    return file if isinstance(file, bytes) else file.read(MAX_DOCX_BYTES + 1)


class StagedFile:
    """A DOCX written next to its final place. promote() moves it in; undo() puts everything back."""

    def __init__(self, temp: Path, target: Path, relative: str) -> None:
        self.temp, self.target, self.relative = temp, target, relative
        self._backup: Optional[Path] = None
        self._promoted = False

    def promote(self) -> None:
        if self.target.exists():
            self._backup = self.target.with_name(self.target.name + ".bak")
            os.replace(self.target, self._backup)
        os.replace(self.temp, self.target)
        os.chmod(self.target, PRIVATE_FILE)
        self._promoted = True

    def undo(self) -> None:
        """Roll back: restore the old file, or remove the new one. Never raises."""
        try:
            if not self._promoted:
                self.temp.unlink(missing_ok=True)
            elif self._backup is not None:
                os.replace(self._backup, self.target)
            else:
                self.target.unlink(missing_ok=True)
        except OSError:
            pass

    def finish(self) -> None:
        """Commit succeeded: drop the backup. Never raises."""
        try:
            if self._backup is not None:
                self._backup.unlink(missing_ok=True)
        except OSError:
            pass


class LocalTemplateStorage:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root is not None else template_storage_root()

    def relative_path(self, template_name: str, version: str) -> str:
        """The only way a stored path is made: from a validated name and version."""
        if not NAME_RE.match(template_name or "") or not VERSION_RE.match(version or ""):
            raise InvalidTemplatePath("template name or version is not in the allowed format")
        return f"{self.root.name}/{template_name}/v{version}/{template_name}_v{version}.docx"

    def validate_template_path(self, path: object) -> Path:
        """Return the absolute path for a stored relative path, or raise InvalidTemplatePath."""
        if not isinstance(path, str) or not path or len(path) > 400:
            raise InvalidTemplatePath("path is empty or too long")
        match = RELATIVE_RE.match(path)
        if match is None or match.group("root") != self.root.name:
            raise InvalidTemplatePath("path is not in the template storage format")
        real_root = self.root.resolve()
        resolved = (self.root.parent / path).resolve()
        if not resolved.is_relative_to(real_root):
            raise InvalidTemplatePath("path resolves outside the template storage root")
        return resolved

    def get_template_file_path(self, template_id: uuid.UUID, lookup: Callable[[uuid.UUID], Optional[str]]) -> Path:
        """lookup(template_id) returns the stored relative path (from the database) or None."""
        relative = lookup(template_id)
        if not relative:
            raise TemplateFileMissing(f"template {template_id} has no stored file")
        path = self.validate_template_path(relative)
        if not path.is_file():
            raise TemplateFileMissing(f"template {template_id} file is not on disk")
        return path

    def stage(self, file: Union[bytes, BinaryIO], template_name: str, version: str) -> StagedFile:
        """Write the DOCX to a private temp file beside its final path. Nothing is replaced yet."""
        data = _read(file)
        check_docx(data)
        relative = self.relative_path(template_name, version)
        target = self.validate_template_path(relative)
        self._make_private_dirs(target.parent)
        fd, temp_name = tempfile.mkstemp(dir=target.parent, suffix=".part")  # mkstemp makes it 0600
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            Path(temp_name).unlink(missing_ok=True)
            raise StorageError("could not write the template file") from exc
        return StagedFile(Path(temp_name), target, relative)

    def save_template_file(self, file: Union[bytes, BinaryIO], template_name: str, version: str) -> str:
        """Stage and promote in one step. Returns the relative path to store in the database."""
        staged = self.stage(file, template_name, version)
        staged.promote()
        staged.finish()
        return staged.relative

    def _make_private_dirs(self, version_dir: Path) -> None:
        try:
            version_dir.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
            for directory in (version_dir, version_dir.parent):
                os.chmod(directory, PRIVATE_DIR)
        except OSError as exc:
            raise StorageError("could not create the template directory") from exc
