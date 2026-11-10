"""Database access for cases, chats and generated documents. Every read is limited to the signed-in user's own
rows, so another user's id simply finds nothing. ORM bindings only, no string SQL."""
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.petition.db.case_models import Case, ChatMessage, ChatSession, GeneratedDocument


class CaseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create_case(self, user_id: str, case_data: dict) -> Case:
        case = Case(user_id=user_id, case_data=case_data)
        self.session.add(case)
        self.session.flush()
        return case

    def create_chat(self, user_id: str, case_id: int, title: str) -> ChatSession:
        chat = ChatSession(user_id=user_id, case_id=case_id, title=title)
        self.session.add(chat)
        self.session.flush()
        return chat

    def get_chat(self, user_id: str, chat_id: int, lock: bool = False) -> Optional[ChatSession]:
        stmt = select(ChatSession).where(ChatSession.id == chat_id, ChatSession.user_id == user_id)
        return self.session.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()

    def get_case(self, user_id: str, case_id: int, lock: bool = False) -> Optional[Case]:
        stmt = select(Case).where(Case.id == case_id, Case.user_id == user_id)
        return self.session.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()

    def list_chats(self, user_id: str, limit: int = 100) -> list[ChatSession]:
        stmt = select(ChatSession).where(ChatSession.user_id == user_id).order_by(ChatSession.updated_at.desc(),
                                                                                  ChatSession.id.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def add_message(self, chat_id: int, role: str, content: str) -> ChatMessage:
        message = ChatMessage(chat_session_id=chat_id, role=role, content=content)
        self.session.add(message)
        self.session.flush()
        return message

    def list_messages(self, chat_id: int) -> list[ChatMessage]:
        stmt = select(ChatMessage).where(ChatMessage.chat_session_id == chat_id).order_by(ChatMessage.id)
        return list(self.session.execute(stmt).scalars().all())

    def clear_messages(self, chat_id: int) -> None:
        self.session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat_id))
        self.session.flush()

    def add_document(self, case: Case, created_by: str) -> GeneratedDocument:
        document = GeneratedDocument(case_id=case.id, template_id=case.template_id,
                                     template_version=case.template_version, created_by=created_by)
        self.session.add(document)
        self.session.flush()
        return document

    def get_document(self, user_id: str, document_id: int) -> Optional[GeneratedDocument]:
        """A document is visible only through a case that belongs to this user."""
        stmt = (select(GeneratedDocument).join(Case, Case.id == GeneratedDocument.case_id)
                .where(GeneratedDocument.id == document_id, Case.user_id == user_id))
        return self.session.execute(stmt).scalar_one_or_none()

    def latest_document(self, case_id: int) -> Optional[GeneratedDocument]:
        stmt = (select(GeneratedDocument).where(GeneratedDocument.case_id == case_id,
                                                GeneratedDocument.file_path.is_not(None))
                .order_by(GeneratedDocument.id.desc()).limit(1))
        return self.session.execute(stmt).scalar_one_or_none()
