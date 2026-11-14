"""SQLAlchemy models for template builds: an uploaded petition that is turned into a draft template.
Tables match Alembic migration 0008. A build never keeps client facts: the draft JSON is already masked and the
source file is deleted once the build is saved or discarded."""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.petition.db.template_models import TemplateBase, _created, _in, _updated

BUILD_STATUSES = ("queued", "running", "ready_for_review", "failed", "saved", "discarded")
EVENT_STATUSES = ("started", "done", "warning", "failed", "skipped")
ACTIVE_STATUSES = ("queued", "running")


class TemplateBuild(TemplateBase):
    __tablename__ = "template_builds"
    __table_args__ = (
        CheckConstraint(_in("status", BUILD_STATUSES), name="ck_builds_status"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="ck_builds_progress"),
        Index("ix_template_builds_created_by", "created_by"),
        Index("ix_template_builds_status", "status"),
        Index("ix_template_builds_source_sha256", "source_sha256"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    source_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    source_path: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    stage: Mapped[Optional[str]] = mapped_column(Text)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[Optional[str]] = mapped_column(Text)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    draft_json: Mapped[Optional[dict]] = mapped_column(JSONB)
    report: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    decisions: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    template_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("templates.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class TemplateBuildEvent(TemplateBase):
    __tablename__ = "template_build_events"
    __table_args__ = (
        CheckConstraint(_in("status", EVENT_STATUSES), name="ck_build_events_status"),
        Index("ix_template_build_events_build_id", "build_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    build_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("template_builds.id", ondelete="CASCADE"), nullable=False)
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
