"""SQLAlchemy 2.0 models for cases, chats and generated documents. Tables match Alembic migration 0007."""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.petition.db.template_models import RELATIVE_PATH_RULE, TemplateBase, _in

CASE_STATUSES = ("collecting", "template_choice_needed", "no_template", "ready", "generated")
MESSAGE_ROLES = ("user", "assistant", "system")
DOCUMENT_STATUSES = ("draft", "reviewed", "approved")
FK_RESTRICT = {"ondelete": "RESTRICT"}


def _created() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _updated() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Case(TemplateBase):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(_in("status", CASE_STATUSES), name="ck_cases_status"),
        Index("ix_cases_user_id", "user_id"),
        Index("ix_cases_template_id", "template_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    template_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("templates.id", **FK_RESTRICT))
    template_version: Mapped[Optional[str]] = mapped_column(Text)
    petition_type: Mapped[Optional[str]] = mapped_column(Text)
    jurisdiction: Mapped[Optional[str]] = mapped_column(Text)
    language: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="collecting")
    case_data: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ChatSession(TemplateBase):
    __tablename__ = "chat_sessions"
    __table_args__ = (Index("ix_chat_sessions_user_id", "user_id"), Index("ix_chat_sessions_case_id", "case_id"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("cases.id", **FK_RESTRICT), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ChatMessage(TemplateBase):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(_in("role", MESSAGE_ROLES), name="ck_chat_messages_role"),
        Index("ix_chat_messages_session_id", "chat_session_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_session_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chat_sessions.id", **FK_RESTRICT),
                                                 nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()


class GeneratedDocument(TemplateBase):
    __tablename__ = "generated_documents"
    __table_args__ = (
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="ck_generated_documents_status"),
        CheckConstraint(RELATIVE_PATH_RULE, name="ck_generated_documents_path_relative"),
        Index("ix_generated_documents_case_id", "case_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("cases.id", **FK_RESTRICT), nullable=False)
    template_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("templates.id", **FK_RESTRICT), nullable=False)
    template_version: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    file_path: Mapped[Optional[str]] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()
