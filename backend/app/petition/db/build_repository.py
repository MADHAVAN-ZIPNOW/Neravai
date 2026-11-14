"""Database access for template builds. ORM bindings only. Each method is one short unit of work, so the background
worker never holds a transaction open while the model thinks."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.petition.builder.match import Candidate
from app.petition.db.build_models import ACTIVE_STATUSES, TemplateBuild, TemplateBuildEvent
from app.petition.db.template_models import Template, TemplateSection

STALE_AFTER = timedelta(minutes=30)  # a running build with no news for this long was lost in a restart


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BuildRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, user: str, source_name: str, sha256: str, size: int) -> TemplateBuild:
        row = TemplateBuild(created_by=user, source_name=source_name, source_sha256=sha256, source_bytes=size)
        self.session.add(row)
        self.session.flush()
        return row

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
