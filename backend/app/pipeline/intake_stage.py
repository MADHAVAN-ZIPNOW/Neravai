import hashlib
import os
import zipfile

from app.core.config import settings
from app.core.fsutil import data_dir
from app.pipeline.context import JobContext
from app.pipeline.errors import EarlyFinish, PermanentError
from app.pipeline.filetype import detect_type
from app.pipeline.image_triage import classify_image
from app.pipeline.shortcuts import shortcut_target
from app.services.image_hold import HOLD_FOLDER, is_approved, remember_held

MAX_ZIP_MEMBERS = 20000
MAX_ZIP_BYTES = 8 * 1024 ** 3
MAX_ZIP_DEPTH = 2
UNZIP_SUFFIX = "__unzipped"


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_pdf_openable(path: str) -> None:
    import fitz

    try:
        document = fitz.open(path)
    except Exception as error:
        raise PermanentError(f"corrupt PDF: {error}")
    if document.needs_pass or document.is_encrypted:
        raise PermanentError("encrypted or password-protected PDF")
    if document.page_count == 0:
        raise PermanentError("PDF has no pages")
    document.close()


def unpack_zip(ctx: JobContext, rel_dir: str, stem: str) -> int:
    rel_path = ctx.meta["rel_path"]
    if rel_path.count(UNZIP_SUFFIX) >= MAX_ZIP_DEPTH:
        raise PermanentError("archive nested too deeply")
    destination = os.path.abspath(os.path.join(data_dir("incoming"), rel_dir, stem + UNZIP_SUFFIX))
    count = 0
    with zipfile.ZipFile(ctx.source_path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_MEMBERS or sum(e.file_size for e in entries) > MAX_ZIP_BYTES:
            raise PermanentError("archive too large (possible zip bomb)")
        for entry in entries:
            target = os.path.abspath(os.path.join(destination, entry.filename))
            if entry.is_dir() or not target.startswith(destination + os.sep):
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(entry) as source, open(target, "wb") as out:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    out.write(block)
            count += 1
    return count


def validate(ctx: JobContext) -> None:
    path = ctx.source_path
    name = os.path.basename(path)
    rel_path = ctx.meta["rel_path"]
    rel_dir = os.path.dirname(rel_path)
    folders = {part.lower() for part in rel_dir.replace("\\", "/").split("/") if part}
    if folders & set(settings.index_exclude_folders):
        raise EarlyFinish("COMPLETED_WITH_WARNINGS", "folder is excluded from indexing", "processed/_excluded")
    if name.startswith("~$") or name.startswith("."):
        raise PermanentError("temporary or hidden file")
    size = os.path.getsize(path)
    if size == 0:
        raise PermanentError("empty file")
    if size > settings.max_file_bytes:
        raise PermanentError("file larger than the allowed maximum")
    file_type, problem = detect_type(path)
    if problem:
        raise PermanentError(problem)
    if file_type == "pdf":
        check_pdf_openable(path)
    ctx.meta.update(
        file_type=file_type,
        file_hash=sha256_file(path),
        matter_name=os.path.basename(rel_dir) or None,
    )
    ctx.save_meta()
    if file_type == "lnk":  # a shortcut has no text: record what it points to, and set it aside
        target = shortcut_target(path)
        pointer = f"points to '{target}'" if target else "its target could not be read"
        raise EarlyFinish("COMPLETED_WITH_WARNINGS",
                          f"Windows shortcut ({pointer}); it holds no document text, so the real file is "
                          "processed on its own when it is among the case files", "processed/_shortcuts")
    if file_type == "image" and not is_approved(ctx.meta["file_hash"]):
        verdict = classify_image(path)  # a photographed letter or notice is a document, not a photo
        ctx.meta["image_triage"] = verdict.as_dict()
        ctx.save_meta()
        if verdict.kind != "document":
            remember_held(rel_path)
            raise EarlyFinish("COMPLETED_WITH_WARNINGS",
                              f"image held in the images folder ({verdict.reason}); send it on from the dashboard's "
                              "Images tab if it should be read", HOLD_FOLDER)
        ctx.info("VALIDATING", f"image reads as a document ({verdict.reason}): processed, not held")
    if file_type == "zip":
        count = unpack_zip(ctx, rel_dir, os.path.splitext(name)[0])
        raise EarlyFinish("COMPLETED", f"unpacked {count} files into incoming", "processed")
