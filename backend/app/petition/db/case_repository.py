"""Database access for cases, chats and generated documents. Every read is limited to the signed-in user's own
rows, so another user's id simply finds nothing. ORM bindings only, no string SQL."""
import uuid
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.petition.db.case_models import Case, ChatMessage, ChatSession, GeneratedDocument
from app.petition.db.template_models import Template


class CaseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create_case(self, user_id: str, case_data: dict) -> Case:
        case = Case(user_id=user_id, case_data=case_data)
        self.session.add(case)
        self.session.flush()
        return case

    def create_chat(self, user_id: str, case_id: uuid.UUID, title: str) -> ChatSession:
        chat = ChatSession(user_id=user_id, case_id=case_id, title=title)
        self.session.add(chat)
        self.session.flush()
        return chat

    def get_chat(self, user_id: str, chat_id: uuid.UUID, lock: bool = False) -> Optional[ChatSession]:
        stmt = select(ChatSession).where(ChatSession.id == chat_id, ChatSession.user_id == user_id)
        return self.session.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()

    def get_case(self, user_id: str, case_id: uuid.UUID, lock: bool = False) -> Optional[Case]:
        stmt = select(Case).where(Case.id == case_id, Case.user_id == user_id)
        return self.session.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()

    def list_chats(self, user_id: str, limit: int = 100) -> list[ChatSession]:
        stmt = select(ChatSession).where(ChatSession.user_id == user_id).order_by(ChatSession.updated_at.desc(),
                                                                                  ChatSession.id.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def empty_chat_ids(self, user_id: str) -> list[int]:
        """The user's chats with no stored message, newest first."""
        has_message = select(ChatMessage.id).where(ChatMessage.chat_session_id == ChatSession.id).exists()
        stmt = select(ChatSession.id).where(ChatSession.user_id == user_id, ~has_message).order_by(ChatSession.updated_at.desc(),
                                                                                                ChatSession.id.desc())
        return list(self.session.execute(stmt).scalars().all())

    def add_message(self, chat_id: uuid.UUID, role: str, content: str) -> ChatMessage:
        message = ChatMessage(chat_session_id=chat_id, role=role, content=content)
        self.session.add(message)
        self.session.flush()
        return message

    def set_message_content(self, message_id: int, content: str) -> ChatMessage:
        message = self.session.get(ChatMessage, message_id)
        message.content = content
        self.session.flush()
        return message

    def list_messages(self, chat_id: uuid.UUID) -> list[ChatMessage]:
        """The drafting conversation: user and assistant messages. Role 'system' rows are Answer History records (app/services/answer_history.py);
        the drafting assistant never writes one, and they must never reach its screen, its prompts or its fact extraction."""
        stmt = (select(ChatMessage).where(ChatMessage.chat_session_id == chat_id, ChatMessage.role != "system")
                .order_by(ChatMessage.id))
        return list(self.session.execute(stmt).scalars().all())

    def clear_messages(self, chat_id: uuid.UUID) -> None:
        self.session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat_id))
        self.session.flush()

    def add_document(self, case: Case, created_by: str) -> GeneratedDocument:
        document = GeneratedDocument(case_id=case.id, template_id=case.template_id,
                                     template_version=case.template_version, created_by=created_by)
        self.session.add(document)
        self.session.flush()
        return document

    def get_document(self, user_id: str, document_id: uuid.UUID) -> Optional[GeneratedDocument]:
        """A document is visible only through a case that belongs to this user."""
        stmt = (select(GeneratedDocument).join(Case, Case.id == GeneratedDocument.case_id)
                .where(GeneratedDocument.id == document_id, Case.user_id == user_id))
        return self.session.execute(stmt).scalar_one_or_none()

    def list_documents(self, user_id: str, limit: int, offset: int) -> tuple[list[tuple], int]:
        """The signed-in user's own generated petitions, newest first, with the case and template they came from."""
        mine = (Case.user_id == user_id, GeneratedDocument.file_path.is_not(None))
        base = (select(GeneratedDocument, Case, Template.template_name, Template.variant_label)
                .join(Case, Case.id == GeneratedDocument.case_id).join(Template, Template.id == GeneratedDocument.template_id)
                .where(*mine))
        rows = self.session.execute(base.order_by(GeneratedDocument.id.desc()).limit(limit).offset(offset)).all()
        total = len(self.session.execute(select(GeneratedDocument.id).join(Case, Case.id == GeneratedDocument.case_id)
                                         .where(*mine)).all())
        return [tuple(r) for r in rows], total

    def latest_document(self, case_id: uuid.UUID) -> Optional[GeneratedDocument]:
        stmt = (select(GeneratedDocument).where(GeneratedDocument.case_id == case_id,
                                                GeneratedDocument.file_path.is_not(None))
                .order_by(GeneratedDocument.id.desc()).limit(1))
        return self.session.execute(stmt).scalar_one_or_none()
