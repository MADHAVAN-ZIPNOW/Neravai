"""Chat operations. A user message is saved first; the local model then extracts facts; the facts, the template
choice and the assistant's reply are saved together. The reply is built from rules, not written by the model.
Nothing here logs message text or case facts."""
import copy
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.petition.db.case_models import ChatMessage, ChatSession
from app.petition.db.case_repository import CaseRepository
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.chat_schema import ChatDetail, ChatMessageOut, ChatSummary, SendMessageResponse
from app.petition.services import case_facts as cf
from app.petition.services.assistant_replies import build_reply, reply_language
from app.petition.services.field_values import InvalidValue, coerce_value
from app.petition.services.quick_facts import quick_parse
from app.petition.services.case_service import load_definition, load_view, own_case
from app.petition.services.case_template_selector import SelectionOutcome, run_selection
from app.petition.services.ollama_client import OllamaClient

log = logging.getLogger("app.chat")
FALLBACK_REPLY = "Details noted.\nவிவரங்கள் பதிவு செய்யப்பட்டன."


class ChatNotFound(Exception):
    pass


def _summary(chat: ChatSession) -> ChatSummary:
    return ChatSummary(id=chat.id, case_id=chat.case_id, title=chat.title, updated_at=chat.updated_at)


def _message(message: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(id=message.id, role=message.role, content=message.content, created_at=message.created_at)


def _own_chat(repo: CaseRepository, user: str, chat_id: int, lock: bool = False) -> ChatSession:
    chat = repo.get_chat(user, chat_id, lock=lock)
    if chat is None:
        raise ChatNotFound()
    return chat


def create_chat(session: Session, user: str, title: str | None) -> ChatSummary:
    """Every chat is linked to its own new case."""
    with session.begin():
        repo = CaseRepository(session)
        case = repo.create_case(user, {"facts": cf.empty_facts(), "fields": {}})
        chat = repo.create_chat(user, case.id, title or "New chat")
        session.refresh(chat)
        return _summary(chat)


def list_chats(session: Session, user: str) -> list[ChatSummary]:
    with session.begin():
        return [_summary(c) for c in CaseRepository(session).list_chats(user)]


def get_chat_detail(session: Session, user: str, chat_id: int) -> ChatDetail:
    with session.begin():
        repo = CaseRepository(session)
        chat = _own_chat(repo, user, chat_id)
        case = own_case(repo, user, chat.case_id, lock=True)
        return ChatDetail(chat=_summary(chat), messages=[_message(m) for m in repo.list_messages(chat.id)],
                          case=load_view(session, case))


def clear_chat(session: Session, user: str, chat_id: int) -> None:
    """Removes the messages only; the case details stay."""
    with session.begin():
        repo = CaseRepository(session)
        repo.clear_messages(_own_chat(repo, user, chat_id, lock=True).id)


def send_message(session: Session, ollama: OllamaClient, user: str, chat_id: int, content: str) -> SendMessageResponse:
    with session.begin():  # step 1: the user's message is kept even if the model is down
        repo = CaseRepository(session)
        chat = _own_chat(repo, user, chat_id)
        case = own_case(repo, user, chat.case_id)
        known_facts = copy.deepcopy((case.case_data or {}).get("facts") or cf.empty_facts())
        repo.add_message(chat.id, "user", content)
        case_id = case.id
    quick = quick_parse(content)  # simple messages are read by rules, instantly
    extracted = quick.facts if quick is not None else None
    source = "rules" if extracted is not None else "model"
    if extracted is None:
        extracted = ollama.extract_case_facts(content, known_facts)  # slow; may raise OllamaError: nothing else is saved
    with session.begin():  # step 2: facts, template choice and reply, together
        repo = CaseRepository(session)
        chat = _own_chat(repo, user, chat_id, lock=True)
        case = own_case(repo, user, case_id, lock=True)
        data = copy.deepcopy(case.case_data or {})
        merged = cf.merge_facts(data.get("facts") or {}, extracted)
        data["facts"] = merged
        stated_now = cf.facts_to_fields(cf.merge_facts(cf.empty_facts(), extracted))
        for key in stated_now:  # what the lawyer just said replaces an earlier manual edit of the same field
            data.setdefault("fields", {}).pop(key, None)
        case.case_data = data
        outcome: SelectionOutcome | None = None
        if case.template_id is None:
            outcome = run_selection(TemplateSelectionRepository(session), case, merged, content, user)
            if case.petition_type and chat.title == "New chat":
                chat.title = f"{case.petition_type} #{chat.id}"
        unreadable = _apply_form_lines(session, case, quick.form) if quick is not None else []
        view = load_view(session, case)
        reply = repo.add_message(chat.id, "assistant",
                                 build_reply(view, outcome, reply_language(content, case.language), unreadable) or FALLBACK_REPLY)
        chat.updated_at = datetime.now(timezone.utc)
        session.flush()
        view = load_view(session, case)
        log.info("chat message handled chat_id=%s case_id=%s source=%s status=%s missing=%s", chat.id, case.id, source,
                 case.status,
                 len(view.missing))
        return SendMessageResponse(assistant_message=_message(reply), case=view)




def _apply_form_lines(session: Session, case, form) -> list[str]:
    """Saves the form details typed as labelled lines. Returns the labels of the lines that were not accepted."""
    unreadable = list(form.problems)
    if not form.fields:
        return unreadable
    definition = load_definition(session, case)
    if definition is None:  # no template yet: these details cannot be checked, so ask for them again later
        return unreadable + ["template"]
    by_key = {d.key: d for d in definition.fields}
    data = copy.deepcopy(case.case_data or {})
    saved = data.setdefault("fields", {})
    for key, raw in form.fields.items():
        try:
            cleaned = coerce_value(by_key[key], raw) if key in by_key else None
        except InvalidValue:
            cleaned = None
        if cleaned is None:
            unreadable.append(key)
        else:
            saved[key] = cleaned
    case.case_data = data
    return unreadable
