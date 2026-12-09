"""Template builds: receive an uploaded petition, turn it into a draft template in the background, and report on it.
Saving and approving are in build_save.py. No client text is ever logged; only ids, stages, counts and error types."""
import uuid
import hashlib
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.petition.builder import duplicate_archive, extract_cache, source_storage
from app.petition.builder.extract import UnsupportedFile, detect_kind, extract
from app.petition.builder.textutil import PLACEHOLDER, norm
from app.petition.builder.llm import ClauseAsker
from app.petition.builder.claude_review import repairer_for_builds, reviewer_for_builds
from app.petition.builder.pipeline import build_template
from app.petition.db.build_models import TemplateBuild
from app.petition.db.build_repository import BuildRepository
from app.petition.schemas.builder_schema import BuildDetail, BuildEvent, BuildSummary, DraftField, DraftSection
from app.petition.services.claude_petition_client import petition_llm
from app.petition.services.petition_llm_client import PetitionLlmClient

log = logging.getLogger("app.template_builder")
STAGE_PROGRESS = {"extract": 10, "segment": 25, "find_facts": 50, "build_template": 70, "verify": 90, "compare": 100}
def _build_workers() -> int:
    """Claude does the heavy work remotely, so BUILDER_WORKERS (default 4) builds run at once."""
    return max(1, min(8, int(os.environ.get("BUILDER_WORKERS") or 4)))


_executor = ThreadPoolExecutor(max_workers=_build_workers(), thread_name_prefix="template-build")


class BuildError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def run_in_background(build_id: uuid.UUID) -> None:
    _executor.submit(run_build, build_id)


def clean_filename(name: str) -> str:
    """Only for display: the base name, no control characters, at most 120 characters. Never used as a path."""
    base = re.split(r"[\\/]", name or "petition")[-1]
    return re.sub(r"[\x00-\x1f]", "", base).strip()[:120] or "petition"


def store_upload(session: Session, user: str, filename: str, data: bytes, runner: Callable[[uuid.UUID], None] = run_in_background,
                 batch_id: Optional[uuid.UUID] = None) -> tuple[TemplateBuild, bool, list[str]]:
    """Stores one uploaded petition and queues its build. Returns (build, created, notes). The same file (by hash, from any
    user) that is still wanted returns its existing build with created=False: no second build is made."""
    try:
        kind = detect_kind(data)
    except UnsupportedFile as exc:
        raise BuildError(422, str(exc)) from exc
    digest = hashlib.sha256(data).hexdigest()
    repo = BuildRepository(session)
    with session.begin():
        existing = repo.find_by_file_hash(digest)
        if existing is not None:
            return existing, False, []
        same_name = repo.find_by_name(clean_filename(filename))
        row = repo.create(user, clean_filename(filename), digest, len(data), batch_id)
        row.source_path = source_storage.write(row.id, kind, data)
        notes = [f"Same file name as upload #{same_name.id}; names are only a hint."] if same_name is not None else []
    runner(row.id)
    return row, True, notes


def submit_build(session: Session, user: str, filename: str, data: bytes,
                 runner: Callable[[uuid.UUID], None] = run_in_background, batch_id: Optional[uuid.UUID] = None) -> TemplateBuild:
    return store_upload(session, user, filename, data, runner, batch_id)[0]


def _register_text(factory, build_id: uuid.UUID, name: str, extracted) -> list[dict]:
    """Hashes the extracted text (a PDF and a DOCX of one petition give the same hash), keeps a private copy for the batch
    comparison, and returns the review flags for an identical text or a repeated file name."""
    text_hash = hashlib.sha256(norm(" ".join(p.text for p in extracted.paras)).encode("utf-8")).hexdigest()
    extract_cache.save(build_id, extracted)
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.set_text_hash(build_id, text_hash)
        same_text, same_name = repo.find_other_by_text_hash(text_hash, build_id), repo.find_by_name(name, build_id)
    if same_text is not None:
        return [{"severity": "blocker", "code": "duplicate_text", "section": None,
                 "message": f"This petition has exactly the same text as upload #{same_text.id}. Delete one of them."}]
    if same_name is not None:
        return [{"severity": "info", "code": "same_file_name", "section": None,
                 "message": f"Another upload (#{same_name.id}) has the same file name. Names are only a hint."}]
    return []


def _archive_if_identical(factory, build_id: uuid.UUID, name: str, path: str, report: dict) -> None:
    """An identical petition (same text as another upload, or same wording as a stored template) is moved to the duplicates
    folder outside the database and its build is discarded, so it never sits in the review list as a blocked build."""
    codes = {f["code"] for f in report.get("flags", [])}
    reason = "same-text" if "duplicate_text" in codes else "same-as-template" if "duplicate_template" in codes else ""
    if not reason or not duplicate_archive.archive(path, build_id, name, reason):
        return
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.add_event(build_id, "duplicate", "done", f"Identical petition ({reason}): copied to the duplicates folder and discarded.", 0)
        repo.mark(build_id, "discarded", source_path=None)
    extract_cache.delete(build_id)
    source_storage.delete(path)


def _apply_notes(report: dict, notes: list[dict]) -> None:
    report.setdefault("flags", []).extend(notes)
    if any(note["severity"] == "blocker" for note in notes):
        report["recommendation"] = "blocked"


def _after_build(build_id: uuid.UUID) -> None:
    """Tells the batch (if any) that one more build finished. It never raises: this runs in the background worker."""
    try:
        from app.petition.services import batch_service
        batch_service.after_build(build_id)
    except Exception as exc:  # noqa: BLE001 - the worker must go on with the next build
        log.error("template build %s: batch follow-up failed: %s", build_id, type(exc).__name__)


_clock = time.monotonic  # one name for the timer, so a test can control the elapsed time


def _event_writer(build_id: uuid.UUID, factory) -> Callable[[str, str, str, int], None]:
    def write(stage: str, status: str, detail: str, duration_ms: int) -> None:
        with factory() as session, session.begin():
            repo = BuildRepository(session)
            repo.add_event(build_id, stage, status, detail, duration_ms)
            if status in ("done", "warning"):
                repo.set_progress(build_id, "running", STAGE_PROGRESS.get(stage, 0), stage)
    return write


def _asker(client: Optional[PetitionLlmClient], write) -> ClauseAsker:
    """The model is used only if it is running and ready; the build never waits on or fails because of it."""
    if client is None:
        return ClauseAsker(None)
    status = client.status()
    if not status.get("model_ready"):
        write("model", "skipped", "The local model is not ready; doubtful clauses are treated as case story.", 0)
        return ClauseAsker(None)
    return ClauseAsker(client)


def run_build(build_id: uuid.UUID, llm: Optional[Callable[[], PetitionLlmClient]] = petition_llm, factory=None) -> None:
    """The background job. It opens its own short database sessions and never raises."""
    from app.petition.api.template_deps import session_factory

    factory = factory or session_factory()
    write = _event_writer(build_id, factory)
    try:
        with factory() as session, session.begin():
            repo = BuildRepository(session)
            row = repo.get(build_id)
            if row is None or not row.source_path:
                return
            path, name = row.source_path, row.source_name
            repo.set_progress(build_id, "running", 2, "extract")
        write("extract", "started", "Reading the text from the uploaded file", 0)
        extract_start = _clock()
        extracted = extract(source_storage.read(path))
        write("extract", "done", f"{extracted.page_count} page(s), {len(extracted.paras)} paragraphs, {extracted.method}",
              int((_clock() - extract_start) * 1000))
        notes = _register_text(factory, build_id, name, extracted)
        with factory() as session:
            names = BuildRepository(session).existing_names()
        asker = _asker(llm() if llm else None, write)

        def candidates(petition_type: str, language: str):
            with factory() as session:
                return BuildRepository(session).candidates(petition_type, language)

        outcome = build_template(extracted, str(build_id), asker, candidates, names, write, asker.summary(),
                                 reviewer=reviewer_for_builds(), repairer=repairer_for_builds())
        outcome.report["stats"]["model"] = asker.summary()
        _apply_notes(outcome.report, notes)
        with factory() as session, session.begin():
            repo = BuildRepository(session)
            repo.finish(build_id, outcome.document, outcome.report)
            repo.set_fingerprints(build_id, outcome.fingerprints)
        _archive_if_identical(factory, build_id, name, path, outcome.report)
    except UnsupportedFile as exc:
        _fail(factory, build_id, "unsupported_file", str(exc))
    except source_storage.SourceMissing:
        _fail(factory, build_id, "source_missing", "The uploaded file is no longer stored. Upload it again.")
    except ValueError as exc:
        _fail(factory, build_id, "no_sections", str(exc)[:200])
    except Exception as exc:  # noqa: BLE001 - a background job must record any failure, never crash silently
        log.error("template build %s failed: %s", build_id, type(exc).__name__, exc_info=False)
        _fail(factory, build_id, "build_error", "The build failed unexpectedly. See the server log for the error type.")
    finally:
        _after_build(build_id)


def _fail(factory, build_id: uuid.UUID, code: str, message: str) -> None:
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.add_event(build_id, "failed", "failed", message, 0)
        repo.fail(build_id, code, message)


def retry_build(session: Session, user: str, build_id: uuid.UUID, is_admin: bool,
                runner: Callable[[uuid.UUID], None] = run_in_background) -> TemplateBuild:
    with session.begin():
        row = get_owned(session, user, build_id, is_admin)
        if row.status != "failed" or not row.source_path:
            raise BuildError(409, "Only a failed build whose file is still stored can be retried")
        BuildRepository(session).reset_for_retry(build_id)
    runner(build_id)
    return row


def discard_build(session: Session, user: str, build_id: uuid.UUID, is_admin: bool) -> None:
    with session.begin():
        row = get_owned(session, user, build_id, is_admin)
        if row.status in ("saved", "discarded"):
            raise BuildError(409, "This build is already finished")
        if row.status in ("queued", "running"):
            raise BuildError(409, "Wait until the build stops, then discard it")
        source_path = row.source_path  # read BEFORE it is cleared: the update below clears it on the loaded row too
        BuildRepository(session).mark(build_id, "discarded", source_path=None)
    extract_cache.delete(build_id)  # the file goes only after the change is saved
    source_storage.delete(source_path)


def get_owned(session: Session, user: str, build_id: uuid.UUID, is_admin: bool) -> TemplateBuild:
    row = BuildRepository(session).get(build_id)
    if row is None or (not is_admin and row.created_by != user):
        raise BuildError(404, "Not found")
    return row


def summary_of(row: TemplateBuild) -> BuildSummary:
    report, decisions = row.report or {}, row.decisions or {}
    return BuildSummary(
        id=row.id, source_name=row.source_name, status=row.status, stage=row.stage, progress=row.progress,
        created_by=row.created_by, created_at=row.created_at, finished_at=row.finished_at, error_message=row.error_message,
        batch_id=row.batch_id,
        confidence=report.get("confidence"), recommendation=report.get("recommendation"),
        petition_type=decisions.get("petition_type") or (report.get("identity") or {}).get("petition_type"),
        decision=decisions.get("decision") or (report.get("match") or {}).get("decision"), template_id=row.template_id)


def detail_of(row: TemplateBuild, events, final_name: Optional[str] = None, final_version: Optional[str] = None) -> BuildDetail:
    document = row.draft_json or {}
    edits = (row.decisions or {}).get("section_edits", {})
    sections = [DraftSection(section_id=s["section_id"], section_name=s["section_name"], section_type=s["section_type"],
                             text=edits.get(s["section_id"], s["cleaned_template_text"]),
                             variables=list(dict.fromkeys(PLACEHOLDER.findall(edits[s["section_id"]])))
                             if s["section_id"] in edits else s["placeholders"], edited=s["section_id"] in edits)
                for s in document.get("document_structure", [])]
    fields = [DraftField(field_key=f["field_key"], field_label=f["field_label"], field_type=f["field_type"],
                         is_required=f["is_required"], sensitive=f["sensitive"]) for f in document.get("template_fields", [])]
    return BuildDetail(**summary_of(row).model_dump(), report=row.report or {}, sections=sections, fields=fields,
                       events=[BuildEvent(stage=e.stage, status=e.status, detail=e.detail, duration_ms=e.duration_ms,
                                          created_at=e.created_at) for e in events],
                       decisions=row.decisions or {}, final_name=final_name, final_version=final_version)
