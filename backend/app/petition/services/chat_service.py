"""Chat operations. A user message is saved first; the local model then extracts facts; the facts, the template
choice and the assistant's reply are saved together. The reply is built from rules, not written by the model.
Nothing here logs message text or case facts."""
import uuid
import copy
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.petition.db.case_models import ChatMessage, ChatSession
from app.petition.db.case_repository import CaseRepository
from app.petition.db.template_selection_repository import TemplateSelectionRepository
from app.petition.schemas.case_facts_schema import ExtractedFacts
from app.petition.schemas.chat_schema import ChatDetail, ChatMessageOut, ChatSummary, SendMessageResponse
from app.petition.services import case_facts as cf
from app.petition.services.assistant_replies import build_reply, reply_language
from app.petition.services.claude_replies import naturalize
from app.petition.services.field_values import InvalidValue, coerce_value
from app.petition.services.quick_facts import quick_parse
from app.petition.services.case_service import load_definition, load_view, own_case
from app.petition.core.ai_settings import usable_template_statuses
from app.petition.services.template_question import (NONE_TO_CHOOSE, NUMBER_ANSWER, PENDING_KEY, apply_answer,
                                                      other_templates_question, wants_other_template)
from app.petition.services.case_template_selector import SelectionOutcome, run_selection
from app.petition.services.petition_llm_client import PetitionLlmClient, PetitionLlmError
from app.petition.services.template_fact_extractor import (askable_fields, MAX_TEXT_CHARS, extract_fields, parse_labelled_lines,
                                                            uses_generic_flow)

READ_FOR_TEMPLATE = "fields_read_for_template"  # the template whose fields have read the whole conversation once
log = logging.getLogger("app.chat")
FALLBACK_REPLY = "Details noted.\nவிவரங்கள் பதிவு செய்யப்பட்டன."


class ChatNotFound(Exception):
    pass


def _summary(chat: ChatSession) -> ChatSummary:
    return ChatSummary(id=chat.id, case_id=chat.case_id, title=chat.title, updated_at=chat.updated_at)


def _message(message: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(id=message.id, role=message.role, content=message.content, created_at=message.created_at)


def _own_chat(repo: CaseRepository, user: str, chat_id: uuid.UUID, lock: bool = False) -> ChatSession:
    chat = repo.get_chat(user, chat_id, lock=lock)
    if chat is None:
        raise ChatNotFound()
    return chat


def create_chat(session: Session, user: str, title: str | None) -> ChatSummary:
    """Every chat is linked to its own new case. An existing empty chat is reused, so 'New chat' never piles up empty chats."""
    with session.begin():
        repo = CaseRepository(session)
        empty = repo.empty_chat_ids(user)
        if empty:
            return _summary(_own_chat(repo, user, empty[0]))
        case = repo.create_case(user, {"facts": cf.empty_facts(), "fields": {}})
        chat = repo.create_chat(user, case.id, title or "New chat")
        session.refresh(chat)
        return _summary(chat)


def list_chats(session: Session, user: str) -> list[ChatSummary]:
    """Chats with messages, plus at most one empty chat (the newest), so old empty chats do not crowd the list."""
    with session.begin():
        repo = CaseRepository(session)
        hidden = set(repo.empty_chat_ids(user)[1:])
        return [_summary(c) for c in repo.list_chats(user) if c.id not in hidden]


def get_chat_detail(session: Session, user: str, chat_id: uuid.UUID) -> ChatDetail:
    with session.begin():
        repo = CaseRepository(session)
        chat = _own_chat(repo, user, chat_id)
        case = own_case(repo, user, chat.case_id, lock=True)
        return ChatDetail(chat=_summary(chat), messages=[_message(m) for m in repo.list_messages(chat.id)],
                          case=load_view(session, case))


def clear_chat(session: Session, user: str, chat_id: uuid.UUID) -> None:
    """Removes the messages only; the case details stay."""
    with session.begin():
        repo = CaseRepository(session)
        repo.clear_messages(_own_chat(repo, user, chat_id, lock=True).id)


def send_message(session: Session, llm: PetitionLlmClient, user: str, chat_id: uuid.UUID, content: str) -> SendMessageResponse:
    with session.begin():  # step 1: the user's message is kept even if the model is down
        repo = CaseRepository(session)
        chat = _own_chat(repo, user, chat_id)
        case = own_case(repo, user, chat.case_id)
        known_facts = copy.deepcopy((case.case_data or {}).get("facts") or cf.empty_facts())
        repo.add_message(chat.id, "user", content)
        case_id = case.id
        change_request = case.template_id is not None and wants_other_template(content)
        generic_template = uses_generic_flow(load_definition(session, case))  # not the divorce template: read its own fields
        awaiting_answer = change_request or (bool((case.case_data or {}).get(PENDING_KEY)) and bool(NUMBER_ANSWER.match(content)))
    skip_divorce_reader = awaiting_answer or generic_template  # '2' to a question is not a fact; other templates have their own fields
    quick = None if skip_divorce_reader else quick_parse(content)  # simple messages are read by rules, instantly
    extracted = quick.facts if quick is not None else (ExtractedFacts() if skip_divorce_reader else None)
    source = "answer" if awaiting_answer else "template" if generic_template else "rules" if extracted is not None else "model"
    if extracted is None:
        extracted = llm.extract_case_facts(content, known_facts)  # slow; may raise PetitionLlmError: nothing else is saved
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
        answered = apply_answer(case, content)
        change_reply = _other_template_reply(session, case, content) if change_request else None
        if answered and case.template_id is not None:
            outcome = SelectionOutcome("selected")
        if case.template_id is None:
            outcome = run_selection(TemplateSelectionRepository(session), case, merged, content, user)
            if case.petition_type and chat.title == "New chat":
                chat.title = f"{case.petition_type} #{chat.id}"
        unreadable = _apply_form_lines(session, case, quick.form) if quick is not None else []
        view = load_view(session, case)
        reply = repo.add_message(chat.id, "assistant",
                                 change_reply or build_reply(view, outcome, reply_language(content, case.language), unreadable)
                                 or FALLBACK_REPLY)
        chat.updated_at = datetime.now(timezone.utc)
        session.flush()
        view = load_view(session, case)
        log.info("chat message handled chat_id=%s case_id=%s source=%s status=%s missing=%s", chat.id, case.id, source,
                 case.status,
                 len(view.missing))
        response = SendMessageResponse(assistant_message=_message(reply), case=view)
    if source != "answer":
        response = _fill_template_fields(session, llm, user, chat_id, case_id, content, outcome, response)
    return naturalize(session, user, chat_id, content, response)  # Claude words the reply when it is on


def _fill_template_fields(session: Session, llm: PetitionLlmClient, user: str, chat_id: uuid.UUID, case_id: uuid.UUID, content: str,
                          outcome: SelectionOutcome | None, response: SendMessageResponse) -> SendMessageResponse:
    """For any template: reads the typed facts into the template's own missing fields (labelled lines by rules, the rest by
    the model), then rewrites the reply with what is still missing."""
    with session.begin():
        repo = CaseRepository(session)
        case = own_case(repo, user, case_id)
        definition = load_definition(session, case)
        # every template, the divorce one too: its own reader covers names and dates, this reads the rest (court, parentage,
        # children, counsel...). An approval switch is the lawyer's own decision, never read from text.
        askable = askable_fields(definition, cf.effective_fields(case.case_data or {})) if definition is not None else []
        fields = [f for f in askable if not f.key.endswith("_approved")]
        # The first time a template is filled, read everything the lawyer has said in this chat (facts typed before the template was
        # chosen must still reach its fields); after that, only the new message.
        first_read = (case.case_data or {}).get(READ_FOR_TEMPLATE) != str(case.template_id)
        said = ("\n\n".join(m.content for m in repo.list_messages(chat_id) if m.role == "user")[-MAX_TEXT_CHARS:] if first_read
                else content)
        template_id = case.template_id
    if not fields:
        return response
    found = parse_labelled_lines(content, fields)
    rest = [f for f in fields if f.key not in found]
    if rest and (len(found) < len([ln for ln in content.splitlines() if ln.strip()]) or first_read):  # a fully labelled new message needs no model
        try:
            found.update(extract_fields(llm, rest, said))
        except PetitionLlmError as exc:  # the message and the first reply are already saved; say nothing more
            log.warning("template field extraction failed: %s", type(exc).__name__)
    if not found and not first_read:
        return response
    with session.begin():
        repo = CaseRepository(session)
        case = own_case(repo, user, case_id, lock=True)
        data = copy.deepcopy(case.case_data or {})
        data.setdefault("fields", {}).update(found)
        data[READ_FOR_TEMPLATE] = str(template_id)  # JSON has no UUID type
        case.case_data = data
        view = load_view(session, case)
        text = build_reply(view, outcome, reply_language(content, case.language)) or FALLBACK_REPLY
        message = repo.set_message_content(response.assistant_message.id, text)
        log.info("template fields filled chat_id=%s case_id=%s filled=%s missing=%s", chat_id, case_id, len(found), len(view.missing))
        return SendMessageResponse(assistant_message=_message(message), case=view)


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


def _other_template_reply(session: Session, case, content: str) -> str:
    """'Another version?': the numbered list of the other usable templates of this petition type. The details are kept."""
    index = 1 if reply_language(content, case.language) == "ta" else 0
    records = TemplateSelectionRepository(session).list_templates(usable_template_statuses())
    question = other_templates_question(records, case.template_id, case.petition_type)
    data = dict(case.case_data or {})
    if question is None:
        data.pop(PENDING_KEY, None)
        case.case_data = data
        return NONE_TO_CHOOSE[index]
    data[PENDING_KEY] = question.to_data()
    case.case_data = data
    return question.render(index)
