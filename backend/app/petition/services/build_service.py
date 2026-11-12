"""Template builds: receive an uploaded petition, turn it into a draft template in the background, and report on it.
Saving and approving are in build_save.py. No client text is ever logged; only ids, stages, counts and error types."""
import hashlib
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.petition.builder import source_storage
from app.petition.builder.extract import UnsupportedFile, detect_kind, extract
from app.petition.builder.llm import ClauseAsker
from app.petition.builder.pipeline import build_template
from app.petition.db.build_models import TemplateBuild
from app.petition.db.build_repository import BuildRepository
from app.petition.schemas.builder_schema import BuildDetail, BuildEvent, BuildSummary, DraftField, DraftSection
from app.petition.services.ollama_client import OllamaClient

log = logging.getLogger("app.template_builder")
STAGE_PROGRESS = {"extract": 10, "segment": 25, "find_facts": 50, "build_template": 70, "verify": 90, "compare": 100}
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="template-build")  # one at a time: the PC is CPU-only


class BuildError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def run_in_background(build_id: int) -> None:
    _executor.submit(run_build, build_id)


def clean_filename(name: str) -> str:
    """Only for display: the base name, no control characters, at most 120 characters. Never used as a path."""
    base = re.split(r"[\\/]", name or "petition")[-1]
    return re.sub(r"[\x00-\x1f]", "", base).strip()[:120] or "petition"


def submit_build(session: Session, user: str, filename: str, data: bytes,
                 runner: Callable[[int], None] = run_in_background) -> TemplateBuild:
    try:
        kind = detect_kind(data)
    except UnsupportedFile as exc:
        raise BuildError(422, str(exc)) from exc
    digest = hashlib.sha256(data).hexdigest()
    repo = BuildRepository(session)
    with session.begin():
        existing = repo.find_open_by_hash(digest, user)
        if existing is not None:
            return existing
        row = repo.create(user, clean_filename(filename), digest, len(data))
        row.source_path = source_storage.write(row.id, kind, data)
    runner(row.id)
    return row


def _event_writer(build_id: int, factory) -> Callable[[str, str, str, int], None]:
    def write(stage: str, status: str, detail: str, duration_ms: int) -> None:
        with factory() as session, session.begin():
            repo = BuildRepository(session)
            repo.add_event(build_id, stage, status, detail, duration_ms)
            if status in ("done", "warning"):
                repo.set_progress(build_id, "running", STAGE_PROGRESS.get(stage, 0), stage)
    return write


def _asker(client: Optional[OllamaClient], write) -> ClauseAsker:
    """The model is used only if it is running and ready; the build never waits on or fails because of it."""
    if client is None:
        return ClauseAsker(None)
    status = client.status()
    if not status.get("model_ready"):
        write("model", "skipped", "The local model is not ready; doubtful clauses are treated as case story.", 0)
        return ClauseAsker(None)
    return ClauseAsker(client)


def run_build(build_id: int, ollama: Optional[Callable[[], OllamaClient]] = OllamaClient, factory=None) -> None:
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
            path = row.source_path
            repo.set_progress(build_id, "running", 2, "extract")
        write("extract", "started", "", 0)
        extracted = extract(source_storage.read(path))
        write("extract", "done", f"{extracted.page_count} page(s), {len(extracted.paras)} paragraphs, {extracted.method}", 0)
        with factory() as session:
            names = BuildRepository(session).existing_names()
        asker = _asker(ollama() if ollama else None, write)

        def candidates(petition_type: str, language: str):
            with factory() as session:
                return BuildRepository(session).candidates(petition_type, language)

        outcome = build_template(extracted, str(build_id), asker, candidates, names, write, asker.summary())
        outcome.report["stats"]["model"] = asker.summary()
        with factory() as session, session.begin():
            BuildRepository(session).finish(build_id, outcome.document, outcome.report)
    except UnsupportedFile as exc:
        _fail(factory, build_id, "unsupported_file", str(exc))
    except source_storage.SourceMissing:
        _fail(factory, build_id, "source_missing", "The uploaded file is no longer stored. Upload it again.")
    except ValueError as exc:
        _fail(factory, build_id, "no_sections", str(exc)[:200])
    except Exception as exc:  # noqa: BLE001 - a background job must record any failure, never crash silently
        log.error("template build %s failed: %s", build_id, type(exc).__name__, exc_info=False)
        _fail(factory, build_id, "build_error", "The build failed unexpectedly. See the server log for the error type.")


def _fail(factory, build_id: int, code: str, message: str) -> None:
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.add_event(build_id, "failed", "failed", message, 0)
        repo.fail(build_id, code, message)


def retry_build(session: Session, user: str, build_id: int, is_admin: bool,
                runner: Callable[[int], None] = run_in_background) -> TemplateBuild:
    with session.begin():
        row = get_owned(session, user, build_id, is_admin)
        if row.status != "failed" or not row.source_path:
            raise BuildError(409, "Only a failed build whose file is still stored can be retried")
        BuildRepository(session).reset_for_retry(build_id)
    runner(build_id)
    return row


def discard_build(session: Session, user: str, build_id: int, is_admin: bool) -> None:
    with session.begin():
        row = get_owned(session, user, build_id, is_admin)
        if row.status in ("saved", "discarded"):
            raise BuildError(409, "This build is already finished")
        if row.status in ("queued", "running"):
            raise BuildError(409, "Wait until the build stops, then discard it")
        BuildRepository(session).mark(build_id, "discarded", source_path=None)
        source_storage.delete(row.source_path)


def get_owned(session: Session, user: str, build_id: int, is_admin: bool) -> TemplateBuild:
    row = BuildRepository(session).get(build_id)
    if row is None or (not is_admin and row.created_by != user):
        raise BuildError(404, "Not found")
    return row


def summary_of(row: TemplateBuild) -> BuildSummary:
    report, decisions = row.report or {}, row.decisions or {}
    return BuildSummary(
        id=row.id, source_name=row.source_name, status=row.status, stage=row.stage, progress=row.progress,
        created_by=row.created_by, created_at=row.created_at, finished_at=row.finished_at, error_message=row.error_message,
        confidence=report.get("confidence"), recommendation=report.get("recommendation"),
        petition_type=decisions.get("petition_type") or (report.get("identity") or {}).get("petition_type"),
        decision=decisions.get("decision") or (report.get("match") or {}).get("decision"), template_id=row.template_id)


def detail_of(row: TemplateBuild, events, final_name: Optional[str] = None, final_version: Optional[str] = None) -> BuildDetail:
    document = row.draft_json or {}
    sections = [DraftSection(section_id=s["section_id"], section_name=s["section_name"], section_type=s["section_type"],
                             text=s["cleaned_template_text"], variables=s["placeholders"])
                for s in document.get("document_structure", [])]
    fields = [DraftField(field_key=f["field_key"], field_label=f["field_label"], field_type=f["field_type"],
                         is_required=f["is_required"], sensitive=f["sensitive"]) for f in document.get("template_fields", [])]
    return BuildDetail(**summary_of(row).model_dump(), report=row.report or {}, sections=sections, fields=fields,
                       events=[BuildEvent(stage=e.stage, status=e.status, detail=e.detail, duration_ms=e.duration_ms,
                                          created_at=e.created_at) for e in events],
                       decisions=row.decisions or {}, final_name=final_name, final_version=final_version)
