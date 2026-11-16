"""SQLAlchemy models for template builds: an uploaded petition that is turned into a draft template.
Tables match Alembic migration 0008. A build never keeps client facts: the draft JSON is already masked and the
source file is deleted once the build is saved or discarded."""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.petition.db.template_models import TemplateBase, _created, _in, _updated

BUILD_STATUSES = ("queued", "running", "ready_for_review", "failed", "saved", "discarded")
EVENT_STATUSES = ("started", "done", "warning", "failed", "skipped")
ACTIVE_STATUSES = ("queued", "running")
REFINE_STATUSES = ("waiting", "running", "done", "not_needed")
UNPACK_STATUSES = ("none", "queued", "running", "done", "failed")
FINISHED_STATUSES = ("ready_for_review", "failed", "saved", "discarded")


class TemplateBuildBatch(TemplateBase):
    """Petitions uploaded together. Once the last one has been sent (closed) and every build has finished, the petitions
    of the same kind are compared with each other (refine_status) to find the wording they all share."""
    __tablename__ = "template_build_batches"
    __table_args__ = (
        CheckConstraint(_in("refine_status", REFINE_STATUSES), name="ck_build_batches_refine_status"),
        CheckConstraint(_in("unpack_status", UNPACK_STATUSES), name="ck_build_batches_unpack_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    closed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    refine_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="waiting")
    refine_report: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    zip_path: Mapped[Optional[str]] = mapped_column(Text)  # the uploaded ZIP while it waits to be unpacked, then null
    unpack_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")
    unpack_error: Mapped[Optional[str]] = mapped_column(Text)
    unpack_report: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = _created()
    refined_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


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
    batch_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("template_build_batches.id", ondelete="SET NULL"))
    source_text_sha256: Mapped[Optional[str]] = mapped_column(Text)  # hash of the normalised extracted text, for duplicates
    fingerprints: Mapped[Optional[list]] = mapped_column(JSONB)  # hashes of the masked sentences; never any text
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
