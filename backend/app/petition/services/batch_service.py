"""Batches of petitions: accept many files, build them one at a time, and, once the last file has arrived and every build has
finished, compare the petitions of the same kind with each other and rebuild each template with the wording they share.
Restart-safe: builds that were queued or running when the server stopped are queued again at start.
Nothing here keeps client text: the comparison uses hashes of masked sentences only."""
import uuid
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.petition.builder import extract_cache, source_storage
from app.petition.builder.batch_compare import common_hashes, known_from_hashes
from app.petition.builder.extract import MAX_BYTES
from app.petition.builder.claude_review import repairer_for_builds, reviewer_for_builds
from app.petition.builder.pipeline import build_template
from app.petition.db.build_models import TemplateBuild
from app.petition.db.build_repository import BuildRepository
from app.petition.services import build_service
from app.petition.services.build_service import BuildError, clean_filename
from app.petition.services.claude_petition_client import petition_llm
from app.petition.services.petition_llm_client import PetitionLlmClient

log = logging.getLogger("app.template_builder")
FILES_PER_REQUEST = 5  # one 150 MB file is read at a time, so a request never holds more than one in memory
MAX_FILES_PER_BATCH = 500
UNGROUPED_TYPE = "other_petition"  # an unrecognised kind is never pooled: it could mix unrelated petitions
Reader = Callable[[], bytes]


@dataclass
class SubmitResult:
    batch_id: uuid.UUID
    accepted: list[tuple[TemplateBuild, list[str]]] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


def _open_batch(repo: BuildRepository, user: str, is_admin: bool, batch_id: Optional[uuid.UUID]):
    if batch_id is None:
        return repo.create_batch(user)
    batch = repo.get_batch(batch_id)
    if batch is None or (not is_admin and batch.created_by != user):
        raise BuildError(404, "Not found")
    if batch.closed:
        raise BuildError(409, "This batch is already closed. Start a new one.")
    return batch


def submit_files(session: Session, user: str, is_admin: bool, files: list[tuple[str, Reader]], batch_id: Optional[uuid.UUID],
                 last: bool, runner: Callable[[uuid.UUID], None] = build_service.run_in_background) -> SubmitResult:
    """Validates and stores up to FILES_PER_REQUEST files, one at a time, and queues their builds. A bad file is rejected
    with its reason, a file already uploaded is reported as a duplicate; neither stops the others."""
    if len(files) > FILES_PER_REQUEST:
        raise BuildError(422, f"Send at most {FILES_PER_REQUEST} files per request")
    repo = BuildRepository(session)
    with session.begin():
        batch = _open_batch(repo, user, is_admin, batch_id)
        result, already = SubmitResult(batch.id), sum(repo.batch_counts(batch.id).values())
    if already + len(files) > MAX_FILES_PER_BATCH:
        raise BuildError(422, f"A batch holds at most {MAX_FILES_PER_BATCH} files")
    for name, read in files:
        display = clean_filename(name)
        data = read()  # one file in memory at a time
        if len(data) > MAX_BYTES:
            result.rejected.append({"file_name": display, "reason": f"Larger than {MAX_BYTES // (1024 * 1024)} MB"})
            continue
        try:
            row, created, notes = build_service.store_upload(session, user, display, data, runner, result.batch_id)
        except BuildError as exc:
            result.rejected.append({"file_name": display, "reason": exc.message})
            continue
        finally:
            del data
        if created:
            result.accepted.append((row, notes))
        else:
            result.duplicates.append({"file_name": display, "existing_build_id": row.id,
                                      "reason": f"The same file is already upload #{row.id}"})
    if last:
        with session.begin():
            repo.close_batch(result.batch_id)
        _maybe_refine(build_service_factory(), result.batch_id)
    return result


def build_service_factory():
    from app.petition.api.template_deps import session_factory
    return session_factory()


def batch_status(session: Session, user: str, is_admin: bool, batch_id: uuid.UUID) -> dict:
    with session.begin():
        repo = BuildRepository(session)
        batch = repo.get_batch(batch_id)
        if batch is None or (not is_admin and batch.created_by != user):
            raise BuildError(404, "Not found")
        counts = repo.batch_counts(batch_id)
        return {"batch_id": batch.id, "created_at": batch.created_at, "closed": batch.closed, "total": sum(counts.values()),
                "queued": counts.get("queued", 0), "running": counts.get("running", 0),
                "ready": counts.get("ready_for_review", 0), "failed": counts.get("failed", 0),
                "saved": counts.get("saved", 0), "discarded": counts.get("discarded", 0),
                "refine_status": batch.refine_status, "refined_groups": list(batch.refine_report or []),
                "unpack_status": batch.unpack_status, "unpack_error": batch.unpack_error,
                "unpack": batch.unpack_report or {}}


def after_build(build_id: uuid.UUID) -> None:
    """Called by the worker after every build. The last build of a closed batch starts the comparison."""
    factory = build_service_factory()
    sweep_if_due(factory)
    with factory() as session, session.begin():
        row = BuildRepository(session).get(build_id)
        batch_id = row.batch_id if row is not None else None
    if batch_id is not None:
        _maybe_refine(factory, batch_id)


def after_unpack(factory, batch_id: uuid.UUID) -> None:
    """The ZIP of a batch has been read (or failed): if no build is left to wait for, the comparison may start."""
    try:
        _maybe_refine(factory, batch_id)
    except Exception as exc:  # noqa: BLE001 - the worker must go on
        log.error("batch %s: follow-up after unpack failed: %s", batch_id, type(exc).__name__)


def _maybe_refine(factory, batch_id: uuid.UUID) -> None:
    with factory() as session, session.begin():
        ready = BuildRepository(session).batch_ready_for_refinement(batch_id)
    if ready:  # the single worker thread runs it after the current job; claim_refinement lets only one run
        build_service._executor.submit(refine_batch, batch_id)


def refine_batch(batch_id: uuid.UUID, factory=None, llm: Optional[Callable[[], PetitionLlmClient]] = petition_llm) -> None:
    """Compares the petitions of one batch kind by kind and rebuilds each with the wording that at least half of them share."""
    factory = factory or build_service_factory()
    try:
        with factory() as session, session.begin():
            repo = BuildRepository(session)
            if not repo.claim_refinement(batch_id):
                return
            builds = [(b.id, b.report or {}, list(b.fingerprints or [])) for b in repo.refinable_builds(batch_id)]
        groups = group_for_comparison(builds)
        report = []
        for (kind, language), items in groups.items():
            if len(items) < 2:
                continue
            common = common_hashes([fingerprints for _id, fingerprints in items])
            if common:
                for build_id, _fingerprints in items:
                    _rebuild(factory, build_id, common, len(items), llm)
            report.append({"petition_type": kind, "language": language, "builds": len(items), "common_sentences": len(common)})
        _finish(factory, batch_id, "done" if report else "not_needed", report)
    except Exception as exc:  # noqa: BLE001 - never leave a batch stuck in 'running'
        log.error("batch %s comparison failed: %s", batch_id, type(exc).__name__)
        _finish(factory, batch_id, "not_needed", [])


def group_for_comparison(builds: list[tuple[uuid.UUID, dict, list[str]]]) -> dict[tuple[str, str], list[tuple[uuid.UUID, list[str]]]]:
    """Builds grouped by (petition type, language). An unrecognised kind is never pooled, and neither is a petition that
    repeats the text of another: a copy would count twice and push its own wording over the "shared" line."""
    groups: dict[tuple[str, str], list[tuple[uuid.UUID, list[str]]]] = defaultdict(list)
    for build_id, report, fingerprints in builds:
        identity = report.get("identity") or {}
        kind, language = identity.get("petition_type"), identity.get("language") or ""
        repeats_text = any(flag.get("code") == "duplicate_text" for flag in report.get("flags", []))
        if kind and kind != UNGROUPED_TYPE and fingerprints and not repeats_text:
            groups[(kind, language)].append((build_id, fingerprints))
    return groups


def _finish(factory, batch_id: uuid.UUID, status: str, report: list[dict]) -> None:
    with factory() as session, session.begin():
        BuildRepository(session).finish_refinement(batch_id, status, report)


def _rebuild(factory, build_id: uuid.UUID, common: set[str], group_size: int, llm) -> bool:
    """Builds the template again with the shared wording known. Skipped if the file's text is gone or the lawyer already
    saved or discarded the build in the meantime."""
    extracted = extract_cache.load(build_id)
    if extracted is None:
        return False
    with factory() as session:
        names = BuildRepository(session).existing_names()
    asker = build_service._asker(llm() if llm else None, lambda *_args: None)

    def candidates(petition_type: str, language: str):
        with factory() as session:
            return BuildRepository(session).candidates(petition_type, language)

    outcome = build_template(extracted, str(build_id), asker, candidates, names, lambda *_args: None, asker.summary(),
                             known_from_hashes(common), reviewer=reviewer_for_builds(),
                             repairer=repairer_for_builds())
    outcome.report["stats"]["model"] = asker.summary()
    outcome.report["stats"]["refined_with"] = group_size
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        row = repo.get(build_id)
        if row is None or row.status != "ready_for_review":
            return False
        kept = [f for f in (row.report or {}).get("flags", []) if f.get("code") in ("duplicate_text", "same_file_name")]
        build_service._apply_notes(outcome.report, kept)
        repo.finish(build_id, outcome.document, outcome.report)
        repo.set_fingerprints(build_id, outcome.fingerprints)
        repo.add_event(build_id, "refine", "done", f"compared with {group_size - 1} similar petition(s)", 0)
    return True


RETENTION_DAYS = 14  # an unreviewed or failed build (and its uploaded file) is discarded after this many days
SWEEP_EVERY_SECONDS = 3600
_last_sweep: Optional[float] = None


def retention_days() -> int:
    try:
        return max(1, int(os.environ.get("BUILDER_RETENTION_DAYS", RETENTION_DAYS)))
    except ValueError:
        return RETENTION_DAYS


def sweep_storage(factory=None) -> int:
    """Deletes uploaded petitions nobody needs any more: builds left unreviewed past the retention period are discarded, and
    every stored file or ZIP that no open build or batch needs is removed. Returns how many folders and ZIPs were removed."""
    factory = factory or build_service_factory()
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.expire_old_builds(retention_days())
        keep_builds, keep_batches = repo.keep_build_ids(), repo.unpacking_batch_ids()
    return source_storage.purge_orphans(keep_builds) + source_storage.purge_orphan_zips(keep_batches)


def sweep_if_due(factory=None) -> None:
    """Runs the storage sweep at most once an hour; called after every build. It never raises."""
    global _last_sweep
    if _last_sweep is not None and time.monotonic() - _last_sweep < SWEEP_EVERY_SECONDS:
        return
    _last_sweep = time.monotonic()
    try:
        sweep_storage(factory)
    except Exception as exc:  # noqa: BLE001 - housekeeping must never stop the worker
        log.error("storage sweep failed: %s", type(exc).__name__)


def resume_unfinished(factory=None) -> int:
    """At server start: builds that were queued or running are queued again, and a closed batch that was waiting for its
    comparison gets it. Returns how many builds were queued again."""
    factory = factory or build_service_factory()
    sweep_if_due(factory)
    with factory() as session, session.begin():
        repo = BuildRepository(session)
        repo.reset_running_refinements()
        ids, batches = repo.unfinished_ids(), repo.waiting_batch_ids()
        for build_id in ids:
            repo.reset_for_retry(build_id)
    for build_id in ids:
        build_service.run_in_background(build_id)
    from app.petition.services import zip_service  # imported here: zip_service imports this module
    with factory() as session, session.begin():
        unpacking = BuildRepository(session).unpack_pending_ids()
    for batch_id in unpacking:  # a ZIP that was being unpacked: members already stored are skipped as duplicates
        build_service._executor.submit(zip_service.unpack_zip, batch_id)
    for batch_id in batches:
        _maybe_refine(factory, batch_id)
    return len(ids)
