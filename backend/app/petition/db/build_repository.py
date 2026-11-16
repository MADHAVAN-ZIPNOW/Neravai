"""Database access for template builds. ORM bindings only. Each method is one short unit of work, so the background
worker never holds a transaction open while the model thinks."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.petition.builder.match import Candidate
from app.petition.db.build_models import ACTIVE_STATUSES, TemplateBuild, TemplateBuildBatch, TemplateBuildEvent
from app.petition.db.template_models import Template, TemplateSection

STALE_AFTER = timedelta(minutes=30)  # a running build with no news for this long was lost in a restart


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BuildRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, user: str, source_name: str, sha256: str, size: int, batch_id: Optional[int] = None) -> TemplateBuild:
        row = TemplateBuild(created_by=user, source_name=source_name, source_sha256=sha256, source_bytes=size,
                            batch_id=batch_id)
        self.session.add(row)
        self.session.flush()
        return row

    # duplicates --------------------------------------------------------------------------------------------------
    def find_by_file_hash(self, sha256: str) -> Optional[TemplateBuild]:
        """The same file (any user) that is still wanted: being built, waiting for review, or already saved."""
        stmt = select(TemplateBuild).where(TemplateBuild.source_sha256 == sha256,
                                           TemplateBuild.status.in_(ACTIVE_STATUSES + ("ready_for_review", "saved")))
        return self.session.execute(stmt.order_by(TemplateBuild.id.desc())).scalars().first()

    def find_by_name(self, source_name: str, exclude_id: Optional[int] = None) -> Optional[TemplateBuild]:
        """An earlier build with the same file name (a hint only: names are not reliable)."""
        stmt = select(TemplateBuild).where(func.lower(TemplateBuild.source_name) == source_name.lower(),
                                           TemplateBuild.status != "discarded", TemplateBuild.id != (exclude_id or 0))
        return self.session.execute(stmt.order_by(TemplateBuild.id.desc())).scalars().first()

    def find_other_by_text_hash(self, text_hash: str, build_id: int) -> Optional[TemplateBuild]:
        """Another build with exactly the same text (a PDF and a DOCX of one petition), still wanted."""
        stmt = select(TemplateBuild).where(TemplateBuild.source_text_sha256 == text_hash, TemplateBuild.id != build_id,
                                           TemplateBuild.status.in_(ACTIVE_STATUSES + ("ready_for_review", "saved")))
        return self.session.execute(stmt.order_by(TemplateBuild.id)).scalars().first()

    def set_text_hash(self, build_id: int, text_hash: str) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(source_text_sha256=text_hash))

    def set_fingerprints(self, build_id: int, fingerprints: list[str]) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(fingerprints=fingerprints))

    # batches -----------------------------------------------------------------------------------------------------
    def create_batch(self, user: str) -> TemplateBuildBatch:
        batch = TemplateBuildBatch(created_by=user)
        self.session.add(batch)
        self.session.flush()
        return batch

    def get_batch(self, batch_id: int) -> Optional[TemplateBuildBatch]:
        return self.session.get(TemplateBuildBatch, batch_id)

    def batch_counts(self, batch_id: int) -> dict[str, int]:
        rows = self.session.execute(select(TemplateBuild.status, func.count()).where(TemplateBuild.batch_id == batch_id)
                                    .group_by(TemplateBuild.status)).all()
        return {status: count for status, count in rows}

    def set_zip(self, batch_id: int, zip_path: Optional[str], status: Optional[str] = None) -> None:
        values: dict = {"zip_path": zip_path}
        if status is not None:
            values["unpack_status"] = status
        self.session.execute(update(TemplateBuildBatch).where(TemplateBuildBatch.id == batch_id).values(**values))

    def set_unpack(self, batch_id: int, status: str, report: dict, error: Optional[str] = None) -> None:
        self.session.execute(update(TemplateBuildBatch).where(TemplateBuildBatch.id == batch_id).values(
            unpack_status=status, unpack_report=report, unpack_error=error))

    def unpack_pending_ids(self) -> list[int]:
        """Batches whose ZIP was accepted but not fully unpacked when the server stopped."""
        stmt = select(TemplateBuildBatch.id).where(TemplateBuildBatch.unpack_status.in_(("queued", "running")),
                                                   TemplateBuildBatch.zip_path.is_not(None))
        return list(self.session.execute(stmt.order_by(TemplateBuildBatch.id)).scalars().all())

    def close_batch(self, batch_id: int) -> None:
        self.session.execute(update(TemplateBuildBatch).where(TemplateBuildBatch.id == batch_id).values(closed=True))

    def claim_refinement(self, batch_id: int) -> bool:
        """True for exactly one caller: only the one that moves a closed batch from 'waiting' to 'running' may refine it."""
        stmt = update(TemplateBuildBatch).where(TemplateBuildBatch.id == batch_id, TemplateBuildBatch.closed.is_(True),
                                                TemplateBuildBatch.refine_status == "waiting").values(refine_status="running")
        return (self.session.execute(stmt).rowcount or 0) == 1

    def finish_refinement(self, batch_id: int, status: str, report: list[dict]) -> None:
        self.session.execute(update(TemplateBuildBatch).where(TemplateBuildBatch.id == batch_id).values(
            refine_status=status, refine_report=report, refined_at=_now()))

    def batch_ready_for_refinement(self, batch_id: int) -> bool:
        """The batch is closed, still waiting, and every one of its builds has finished."""
        batch = self.get_batch(batch_id)
        if batch is None or not batch.closed or batch.refine_status != "waiting":
            return False
        return not any(status in ACTIVE_STATUSES for status in self.batch_counts(batch_id))

    def refinable_builds(self, batch_id: int) -> list[TemplateBuild]:
        stmt = select(TemplateBuild).where(TemplateBuild.batch_id == batch_id, TemplateBuild.status == "ready_for_review")
        return list(self.session.execute(stmt.order_by(TemplateBuild.id)).scalars().all())

    def reset_running_refinements(self) -> None:
        """A comparison that was running when the server stopped starts over (it only rebuilds drafts, so it is safe)."""
        self.session.execute(update(TemplateBuildBatch).where(TemplateBuildBatch.refine_status == "running").values(
            refine_status="waiting"))

    def keep_build_ids(self) -> set[int]:
        """Builds whose uploaded file is still needed: being built, waiting for review, or failed (a retry needs it)."""
        stmt = select(TemplateBuild.id).where(TemplateBuild.status.in_(ACTIVE_STATUSES + ("ready_for_review", "failed")))
        return set(self.session.execute(stmt).scalars().all())

    def expire_old_builds(self, days: int) -> int:
        """Builds left unreviewed (or failed) for longer than the retention period are discarded; returns how many."""
        cutoff = _now() - timedelta(days=days)
        stmt = select(TemplateBuild.id).where(TemplateBuild.status.in_(("ready_for_review", "failed")),
                                              TemplateBuild.updated_at < cutoff)
        ids = list(self.session.execute(stmt).scalars().all())
        for build_id in ids:
            self.mark(build_id, "discarded", source_path=None)
        return len(ids)

    def unpacking_batch_ids(self) -> set[int]:
        stmt = select(TemplateBuildBatch.id).where(TemplateBuildBatch.unpack_status.in_(("queued", "running")))
        return set(self.session.execute(stmt).scalars().all())

    def unfinished_ids(self) -> list[int]:
        """Builds that were queued or running when the server stopped, oldest first."""
        stmt = select(TemplateBuild.id).where(TemplateBuild.status.in_(ACTIVE_STATUSES), TemplateBuild.source_path.is_not(None))
        return list(self.session.execute(stmt.order_by(TemplateBuild.id)).scalars().all())

    def waiting_batch_ids(self) -> list[int]:
        stmt = select(TemplateBuildBatch.id).where(TemplateBuildBatch.closed.is_(True),
                                                   TemplateBuildBatch.refine_status == "waiting")
        return list(self.session.execute(stmt).scalars().all())

    def get(self, build_id: int) -> Optional[TemplateBuild]:
        return self.session.get(TemplateBuild, build_id)

    def get_for_update(self, build_id: int) -> Optional[TemplateBuild]:
        return self.session.execute(select(TemplateBuild).where(TemplateBuild.id == build_id).with_for_update()).scalar_one_or_none()

    def find_open_by_hash(self, sha256: str, user: str) -> Optional[TemplateBuild]:
        """The same file already being built or waiting for review by this user: no second build is made."""
        stmt = select(TemplateBuild).where(TemplateBuild.source_sha256 == sha256, TemplateBuild.created_by == user,
                                           TemplateBuild.status.in_(ACTIVE_STATUSES + ("ready_for_review",)))
        return self.session.execute(stmt.order_by(TemplateBuild.id.desc())).scalars().first()

    def list_builds(self, user: str, everyone: bool, limit: int, offset: int) -> tuple[list[TemplateBuild], int]:
        stmt = select(TemplateBuild).where(TemplateBuild.status != "discarded")
        if not everyone:
            stmt = stmt.where(TemplateBuild.created_by == user)
        rows = self.session.execute(stmt.order_by(TemplateBuild.id.desc()).limit(limit).offset(offset)).scalars().all()
        total = len(self.session.execute(stmt.with_only_columns(TemplateBuild.id)).all())
        return list(rows), total

    def events(self, build_id: int) -> list[TemplateBuildEvent]:
        stmt = select(TemplateBuildEvent).where(TemplateBuildEvent.build_id == build_id).order_by(TemplateBuildEvent.id)
        return list(self.session.execute(stmt).scalars().all())

    def add_event(self, build_id: int, stage: str, status: str, detail: str, duration_ms: int) -> None:
        self.session.add(TemplateBuildEvent(build_id=build_id, stage=stage, status=status, detail=detail[:500] or None,
                                            duration_ms=duration_ms))
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(stage=stage, updated_at=_now()))

    def set_progress(self, build_id: int, status: str, progress: int, stage: Optional[str] = None) -> None:
        values: dict = {"status": status, "progress": progress, "updated_at": _now()}
        if stage is not None:
            values["stage"] = stage
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(**values))

    def finish(self, build_id: int, draft: dict, report: dict) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(
            status="ready_for_review", progress=100, stage="done", draft_json=draft, report=report, error_code=None,
            error_message=None, finished_at=_now(), updated_at=_now()))

    def fail(self, build_id: int, code: str, message: str) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(
            status="failed", error_code=code, error_message=message[:300], finished_at=_now(), updated_at=_now()))

    def recover_stale(self) -> int:
        stmt = update(TemplateBuild).where(TemplateBuild.status.in_(ACTIVE_STATUSES),
                                           TemplateBuild.updated_at < _now() - STALE_AFTER).values(
            status="failed", error_code="interrupted", error_message="The build was interrupted (the server restarted). "
            "Press Retry.", finished_at=_now())
        return self.session.execute(stmt).rowcount or 0

    def set_decisions(self, build_id: int, decisions: dict) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(decisions=decisions, updated_at=_now()))

    def mark(self, build_id: int, status: str, template_id: Optional[int] = None, source_path: Optional[str] = "keep") -> None:
        values: dict = {"status": status, "updated_at": _now(), "finished_at": _now()}
        if status in ("saved", "discarded"):
            values["fingerprints"] = None  # nothing is kept about a petition once it is saved or discarded
        if template_id is not None:
            values["template_id"] = template_id
        if source_path != "keep":
            values["source_path"] = source_path
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(**values))

    def set_source_path(self, build_id: int, path: str) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(source_path=path))

    def reset_for_retry(self, build_id: int) -> None:
        self.session.execute(update(TemplateBuild).where(TemplateBuild.id == build_id).values(
            status="queued", progress=0, stage=None, error_code=None, error_message=None, finished_at=None, updated_at=_now()))

    def existing_names(self) -> set[str]:
        return set(self.session.execute(select(Template.template_name).distinct()).scalars().all())

    def candidates(self, petition_type: str, language: str) -> list[Candidate]:
        """The newest version of every stored template of this petition type and language, with its sections."""
        rows = self.session.execute(select(Template).where(Template.petition_type == petition_type,
                                                          Template.language == language)).scalars().all()
        newest: dict[str, Template] = {}
        for row in rows:
            key = tuple(int(p) if p.isdigit() else 0 for p in row.version.split("."))
            if row.template_name not in newest or key > tuple(
                    int(p) if p.isdigit() else 0 for p in newest[row.template_name].version.split(".")):
                newest[row.template_name] = row
        out = []
        for row in newest.values():
            sections = self.session.execute(select(TemplateSection.section_id, TemplateSection.cleaned_template_text).where(
                TemplateSection.template_id == row.id).order_by(TemplateSection.section_order)).all()
            out.append(Candidate(row.id, row.template_name, row.version, row.variant_label, [(s, t) for s, t in sections]))
        return out

    def tag_template(self, template_id: int, label: Optional[str], description: Optional[str], fingerprint: str,
                     build_id: int) -> None:
        self.session.execute(update(Template).where(Template.id == template_id).values(
            variant_label=label, variant_description=description, content_fingerprint=fingerprint, build_id=build_id))
