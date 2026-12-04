"""ZIP intake: one uploaded ZIP holding many petitions (any supported format) is checked, stored privately and unpacked by the
background worker, one member at a time, into one batch. A member's name is only shown, never used as a path. Everything
that can hurt the server is refused before anything is stored: a file that is not a ZIP, encrypted members, too many
members, too much unpacked data, and compression ratios typical of a ZIP bomb. Restart-safe: an unfinished unpack resumes."""
import uuid
import logging
import os
import shutil
import zipfile
from pathlib import Path
from typing import BinaryIO, Optional

from sqlalchemy.orm import Session

from app.petition.builder import source_storage
from app.petition.builder.extract import MAX_BYTES
from app.petition.db.build_repository import BuildRepository
from app.petition.services import batch_service, build_service
from app.petition.services.build_service import BuildError, clean_filename

log = logging.getLogger("app.template_builder")
MAX_ZIP_BYTES = 2 * 1024 ** 3
MAX_ZIP_MEMBERS = batch_service.MAX_FILES_PER_BATCH
MAX_UNPACKED_BYTES = 6 * 1024 ** 3
MAX_RATIO = 200  # unpacked size / packed size above this, for a member of 10 MB or more, is treated as a ZIP bomb
RATIO_CHECK_FROM = 10 * 1024 * 1024
LIST_CAP = 200  # the report keeps this many duplicate and rejected entries; the *_total numbers are exact
PROGRESS_EVERY = 5
FREE_SPACE_FACTOR = 3  # the ZIP is stored once and a member is held while it is unpacked
NOISE_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
ZIP_MAGIC = b"PK\x03\x04"


def zip_file(batch_id: uuid.UUID) -> Path:
    """Where a batch's ZIP is kept while it waits: built from the batch number only."""
    if not isinstance(batch_id, uuid.UUID):
        raise ValueError("invalid batch")
    return source_storage.root() / "zips" / f"{batch_id}.zip"


def _relative(batch_id: uuid.UUID) -> str:
    return f"{source_storage.root().name}/zips/{batch_id}.zip"


def _is_noise(name: str) -> bool:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name.startswith("__MACOSX/") or base in NOISE_NAMES or base.startswith(("~$", "._"))


def members_of(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """The real files of a ZIP: no folders, no operating-system leftovers."""
    return [i for i in archive.infolist() if not i.is_dir() and not _is_noise(i.filename)]


def inspect(fileobj: BinaryIO) -> list[zipfile.ZipInfo]:
    """Reads only the ZIP's table of contents and refuses anything unsafe. Raises BuildError 422."""
    try:
        archive = zipfile.ZipFile(fileobj)
    except zipfile.BadZipFile as exc:
        raise BuildError(422, "The file is not a valid ZIP.") from exc
    members = members_of(archive)
    if not members:
        raise BuildError(422, "The ZIP has no files in it.")
    if len(members) > MAX_ZIP_MEMBERS:
        raise BuildError(422, f"The ZIP holds {len(members)} files; the most one ZIP may hold is {MAX_ZIP_MEMBERS}.")
    if any(i.flag_bits & 0x1 for i in members):
        raise BuildError(422, "The ZIP is password protected. Remove the password and upload it again.")
    if sum(i.file_size for i in members) > MAX_UNPACKED_BYTES:
        raise BuildError(422, f"The files in the ZIP add up to more than {MAX_UNPACKED_BYTES // 1024 ** 3} GB unpacked.")
    for info in members:
        if info.file_size >= RATIO_CHECK_FROM and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
            raise BuildError(422, "The ZIP looks like a ZIP bomb (a file unpacks to far more than it packs from) and was refused.")
    return members


def _require_free_space(size: int) -> None:
    root = source_storage.root()
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < size * FREE_SPACE_FACTOR:
        raise BuildError(507, "There is not enough free disk space to unpack this ZIP.")


def submit_zip(session: Session, user: str, fileobj: BinaryIO) -> int:
    """Checks the ZIP, keeps it in private storage and queues its unpacking. Returns the new batch's number."""
    fileobj.seek(0, os.SEEK_END)
    size = fileobj.tell()
    fileobj.seek(0)
    if size > MAX_ZIP_BYTES:
        raise BuildError(413, f"The ZIP is larger than {MAX_ZIP_BYTES // 1024 ** 2} MB.")
    inspect(fileobj)
    _require_free_space(size)
    fileobj.seek(0)
    repo = BuildRepository(session)
    with session.begin():
        batch = repo.create_batch(user)
        batch_id = batch.id
        repo.set_zip(batch_id, _relative(batch_id), "queued")
    path = zip_file(batch_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=source_storage.PRIVATE_DIR)
        with path.open("wb") as out:
            shutil.copyfileobj(fileobj, out, 1024 * 1024)
        os.chmod(path, source_storage.PRIVATE_FILE)
    except OSError as exc:
        path.unlink(missing_ok=True)
        with session.begin():
            repo.set_zip(batch_id, None, "failed")
            repo.set_unpack(batch_id, "failed", {}, "The ZIP could not be stored.")
        raise BuildError(507, "The ZIP could not be stored on the server.") from exc
    build_service._executor.submit(unpack_zip, batch_id)
    return batch_id


def _empty_report() -> dict:
    return {"found": 0, "accepted": 0, "duplicates_total": 0, "rejected_total": 0, "duplicates": [], "rejected": []}


def _reject(report: dict, name: str, reason: str) -> None:
    report["rejected_total"] += 1
    if len(report["rejected"]) < LIST_CAP:
        report["rejected"].append({"file_name": name, "reason": reason})


def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, name: str) -> tuple[Optional[bytes], str]:
    """(bytes, '') or (None, why it was refused). At most MAX_BYTES + 1 bytes are ever read, whatever the ZIP claims."""
    if info.file_size > MAX_BYTES:
        return None, f"Larger than {MAX_BYTES // (1024 * 1024)} MB"
    try:
        with archive.open(info) as member:
            data = member.read(MAX_BYTES + 1)
    except (RuntimeError, zipfile.BadZipFile, NotImplementedError, OSError):
        return None, "Could not be read from the ZIP (damaged or an unsupported compression)"
    if len(data) > MAX_BYTES:
        return None, f"Larger than {MAX_BYTES // (1024 * 1024)} MB"
    if name.lower().endswith(".zip") and data[:4] == ZIP_MAGIC:
        return None, "A ZIP inside a ZIP is not supported; unpack it and add its files"
    return data, ""


def _unpack_member(factory, archive: zipfile.ZipFile, info: zipfile.ZipInfo, user: str, batch_id: uuid.UUID, report: dict) -> None:
    name = clean_filename(info.filename)
    data, why = _read_member(archive, info, name)
    if data is None:
        _reject(report, name, why)
        return
    try:
        with factory() as session:
            row, created, _notes = build_service.store_upload(session, user, name, data, build_service.run_in_background, batch_id)
    except BuildError as exc:
        _reject(report, name, exc.message)
        return
    if created:
        report["accepted"] += 1
        return
    report["duplicates_total"] += 1
    if len(report["duplicates"]) < LIST_CAP:
        report["duplicates"].append({"file_name": name, "existing_build_id": row.id,
                                     "reason": f"The same file is already upload #{row.id}"})


def _save(factory, batch_id: uuid.UUID, status: str, report: dict, error: Optional[str] = None, close: bool = False) -> None:
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.set_unpack(batch_id, status, report, error)
        if close:
            repo.close_batch(batch_id)
            repo.set_zip(batch_id, None)


def unpack_zip(batch_id: uuid.UUID, factory=None) -> None:
    """The background job: reads the stored ZIP member by member, queueing a build for each good file. A bad member is
    rejected with its reason and the rest go on. At the end the batch is closed so the comparison can start."""
    factory = factory or batch_service.build_service_factory()
    report = _empty_report()
    path = zip_file(batch_id)
    try:
        with factory() as session, session.begin():
            batch = BuildRepository(session).get_batch(batch_id)
            if batch is None or not batch.zip_path:
                return
            user = batch.created_by
            BuildRepository(session).set_unpack(batch_id, "running", report)
        if not path.is_file():
            _save(factory, batch_id, "failed", report, "The uploaded ZIP is no longer stored. Upload it again.", close=True)
            return
        with path.open("rb") as handle, zipfile.ZipFile(handle) as archive:
            members = members_of(archive)
            report["found"] = len(members)
            for count, info in enumerate(members, 1):
                _unpack_member(factory, archive, info, user, batch_id, report)
                if count % PROGRESS_EVERY == 0:
                    _save(factory, batch_id, "running", report)
        _save(factory, batch_id, "done", report, close=True)
    except Exception as exc:  # noqa: BLE001 - a background job must record any failure
        log.error("batch %s unpack failed: %s", batch_id, type(exc).__name__)
        _save(factory, batch_id, "failed", report, f"Unpacking stopped early ({type(exc).__name__}).", close=True)
    finally:
        path.unlink(missing_ok=True)
        batch_service.after_unpack(factory, batch_id)
