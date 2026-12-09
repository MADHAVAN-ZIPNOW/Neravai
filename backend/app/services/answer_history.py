"""Answer History on the EXISTING chat tables (no migration, no new table).

A conversation is a `chat_sessions` row (with the `cases` row every chat already has). Three kinds of turn can live in it:

  draft  petition drafting: the plain user/assistant `chat_messages` the drafting assistant already writes. Untouched.
  ask    a document answer (RAG): ONE `chat_messages` row with role 'system' holding a JSON envelope with the question, the answer text and
         the complete answer (citations included).
  chat   a general Claude reply: the same kind of envelope.

Role 'system' is never written by the petition code, and `CaseRepository.list_messages` leaves it out, so these rows never reach the petition
screen, Claude's petition prompt or fact extraction. A pin is also a 'system' row (`{"v":1,"k":"pin",...}`); a conversation is pinned while such a
row exists. The envelopes are written with compact separators and a fixed key order, so the kind can be found with a cheap LIKE on the prefix.

Every function takes the signed-in username and only ever sees that user's chats (a stranger's id is simply "not found"). Nothing here logs a
question, an answer or a title.
"""
import hmac
import json
import logging
import re
import uuid
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session

from app.db.connection import db
from app.petition.db.case_models import Case, ChatMessage, ChatSession, GeneratedDocument
from app.petition.db.case_repository import CaseRepository
from app.petition.services import case_facts as cf
from app.petition.services.chat_service import ChatNotFound
from app.search.access import AccessScope, access_sql
from app.search.filters import like_escape

log = logging.getLogger("app.history")

DEFAULT_TITLE = "New chat"  # the title the drafting assistant gives (and later replaces) on a fresh chat
MAX_TITLE = 120
MAX_TERMS = 8
HIDDEN_REASON = "Some of the sources of this answer are no longer available to you, so the answer is not shown."

ASK_LIKE = '{"v":1,"k":"ask"%'
CHAT_LIKE = '{"v":1,"k":"chat"%'
PIN_LIKE = '{"v":1,"k":"pin"%'
PIN_EVENT = '{"v":1,"k":"pin","pinned":true}'
SHARE_LIKE = '{"v":1,"k":"share"%'
SEEN_LIKE = '{"v":1,"k":"seen"%'  # the read marker of Notifications: {"v":1,"k":"seen","upto":<id of the newest message the user has seen>}
TOKEN_PATTERN = re.compile(r"^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\.([A-Za-z0-9_-]{16,64})$")


# ---- the stored envelope -------------------------------------------------------------------------------------------------------------

def envelope(kind: str, **fields: Any) -> str:
    """The JSON text of a history row. Key order and separators are fixed: the SQL below finds the kind with LIKE on the prefix."""
    return json.dumps({"v": 1, "k": kind, **fields}, ensure_ascii=False, separators=(",", ":"), default=str)


def parse_envelope(content: str) -> Optional[dict]:
    try:
        value = json.loads(content)
    except ValueError:
        return None
    return value if isinstance(value, dict) and value.get("v") == 1 and isinstance(value.get("k"), str) else None


def parse_id(value: Optional[str]) -> Optional[int]:
    """A plain numeric id as the client sends it (legal-issue updates). Anything else means "none"."""
    text_value = (value or "").strip()
    return int(text_value) if re.fullmatch(r"[0-9]{1,18}", text_value) else None  # ASCII digits only


def parse_chat_id(value: Optional[str]) -> Optional[uuid.UUID]:
    """A conversation id as the client sends it: the chat's UUID. Anything else means "no conversation"."""
    text_value = (value or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", text_value):
        return None
    return uuid.UUID(text_value)


NIL_ID = uuid.UUID(int=0)  # "no message yet": sorts before every real id


def title_from(question: str) -> str:
    one_line = " ".join(question.split())
    return one_line if len(one_line) <= 60 else one_line[:59].rstrip() + "…"


# ---- saving a turn ---------------------------------------------------------------------------------------------------------------------

def save_turn(session: Session, user: str, chat_id: uuid.UUID, kind: str, question: str, answer_text: Optional[str], answer: Optional[dict]) -> bool:
    """Adds one turn to the user's own chat. False when the chat is not theirs. A fresh chat is named after its first question."""
    with session.begin():
        repo = CaseRepository(session)
        chat = repo.get_chat(user, chat_id, lock=True)
        if chat is None:
            return False
        last_id = session.execute(select(ChatMessage.id).where(ChatMessage.chat_session_id == chat.id).order_by(ChatMessage.id.desc()).limit(1)).scalar_one_or_none() or NIL_ID
        has_seen = session.execute(select(ChatMessage.id).where(ChatMessage.chat_session_id == chat.id, ChatMessage.role == "system",
                                                                ChatMessage.content.like(SEEN_LIKE)).limit(1)).first() is not None
        repo.add_message(chat.id, "system", envelope(kind, q=question, a=answer_text, ans=answer))
        if not has_seen:  # the notification baseline: everything before this answer counts as read, this answer is new (see services/notifications.py)
            repo.add_message(chat.id, "system", envelope("seen", upto=str(last_id)))
        if chat.title == DEFAULT_TITLE:
            chat.title = title_from(question)
        chat.updated_at = datetime.now(timezone.utc)
        session.flush()
    return True


def record_turn(user: str, conversation_id: Optional[str], kind: str, question: str, answer_text: Optional[str], answer: Optional[Any] = None) -> bool:
    """The call the answer endpoints make. It NEVER raises: a history problem must not break the answer. It logs the kind of failure only,
    never the question or the answer. `answer` may be a pydantic model (a document answer)."""
    chat_id = parse_chat_id(conversation_id)
    if chat_id is None:
        return False
    try:
        from app.petition.api.template_deps import session_factory  # the shared SQLAlchemy session factory
        payload = answer.model_dump(mode="json") if answer is not None else None
        if payload is not None:
            payload["from_cache"] = False  # shown later as a saved answer, not as "served from the cache"
        with session_factory()() as session:
            return save_turn(session, user, chat_id, kind, question, answer_text, payload)
    except Exception as error:  # noqa: BLE001
        log.warning("history.save failed kind=%s error=%s", kind, type(error).__name__)
        return False


# ---- rename, pin, delete ---------------------------------------------------------------------------------------------------------------

def rename(session: Session, user: str, chat_id: uuid.UUID, title: str) -> None:
    clean = " ".join(title.split())[:MAX_TITLE]
    if not clean:
        raise ValueError("the title cannot be empty")
    with session.begin():
        chat = CaseRepository(session).get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        chat.title = clean
        session.flush()


def set_pinned(session: Session, user: str, chat_id: uuid.UUID, pinned: bool) -> None:
    """Pinned means a pin row exists. Pinning twice or unpinning twice changes nothing."""
    with session.begin():
        repo = CaseRepository(session)
        chat = repo.get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat.id, ChatMessage.role == "system", ChatMessage.content.like(PIN_LIKE)))
        if pinned:
            repo.add_message(chat.id, "system", PIN_EVENT)
        session.flush()


def case_is_blank(case: Case, has_documents: bool) -> bool:
    """A case that holds nothing: no template, no petition type, no facts, no field values and no generated petition."""
    data = case.case_data or {}
    facts = data.get("facts")
    return (case.template_id is None and not case.petition_type and not has_documents and not data.get("fields")
            and (not facts or facts == cf.empty_facts()))


def delete_conversation(session: Session, user: str, chat_id: uuid.UUID) -> None:
    """Removes the chat and its messages. The case is removed too ONLY when it is blank and no other chat uses it; a case with facts, a chosen
    template or a generated petition is always kept (the Generated Petitions screen and any other chat of it are unaffected)."""
    with session.begin():
        repo = CaseRepository(session)
        chat = repo.get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        case_id = chat.case_id
        session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat.id))
        session.execute(delete(ChatSession).where(ChatSession.id == chat.id))
        session.flush()
        case = repo.get_case(user, case_id, lock=True)
        if case is None:
            return
        others = session.execute(select(func.count()).select_from(ChatSession).where(ChatSession.case_id == case_id)).scalar_one()
        documents = session.execute(select(func.count()).select_from(GeneratedDocument).where(GeneratedDocument.case_id == case_id)).scalar_one()
        if others == 0 and case_is_blank(case, documents > 0):
            session.execute(delete(Case).where(Case.id == case_id))


# ---- listing, search, filters, pagination ----------------------------------------------------------------------------------------------

def search_terms(query: str) -> List[str]:
    return query.lower().split()[:MAX_TERMS]


_MARKERS = re.compile(r"\s*\[\d+\](?:\s*,?\s*\[\d+\])*")


def plain(value: str) -> str:
    return re.sub(r"\s+", " ", _MARKERS.sub("", value)).strip()


def snippet_around(value: str, terms: Sequence[str], radius: int = 60) -> Optional[str]:
    clean = plain(value)
    lower = clean.lower()
    hits = sorted(index for index in (lower.find(term) for term in terms) if index >= 0)
    if not hits:
        return None
    start, end = max(0, hits[0] - radius), min(len(clean), hits[0] + radius * 2)
    return f"{'…' if start > 0 else ''}{clean[start:end]}{'…' if end < len(clean) else ''}"


_HAS = "EXISTS (SELECT 1 FROM chat_messages m WHERE m.chat_session_id = cs.id AND {cond})"
_DRAFT = "m.role IN ('user', 'assistant')"
_SYSTEM_LIKE = "m.role = 'system' AND m.content LIKE :{name}"
_KIND_FILTERS = {
    "ask": _HAS.format(cond=_SYSTEM_LIKE.format(name="ask_like")),
    "chat": _HAS.format(cond=_SYSTEM_LIKE.format(name="chat_like")),
    "draft": _HAS.format(cond=_DRAFT),
    "pinned": _HAS.format(cond=_SYSTEM_LIKE.format(name="pin_like")),
}


def _term_clause(index: int) -> str:
    """One search word: found in the title, in a drafting message, or in the question or answer of a stored turn. The answer of a document
    answer is only searched when `ask_answers` is true (see list_history). The quoted source text inside the envelope is never searched."""
    t = f":t{index}"
    return f"""(replace(cs.title, '_', ' ') ILIKE {t}
      OR EXISTS (SELECT 1 FROM chat_messages m WHERE m.chat_session_id = cs.id AND (
           ({_DRAFT} AND m.content ILIKE {t})
        OR (m.role = 'system' AND m.content LIKE :chat_like AND (m.content::jsonb ->> 'q' ILIKE {t} OR m.content::jsonb ->> 'a' ILIKE {t}))
        OR (m.role = 'system' AND m.content LIKE :ask_like AND (m.content::jsonb ->> 'q' ILIKE {t} OR (:ask_answers AND m.content::jsonb ->> 'a' ILIKE {t}))))))"""


def list_history(session: Session, user: str, scope: AccessScope, *, q: str = "", kind: str = "all", date_from: Optional[datetime] = None,
                 date_to: Optional[datetime] = None, limit: int = 50, offset: int = 0) -> Tuple[List[dict], int]:
    """One page of the user's conversations, newest activity first, and the total number that match. Search words must ALL be found
    (anywhere in the conversation); the kind filter, the pin filter and the date range ('to' is exclusive) must all hold too.
    Conversations with nothing in them are left out. For a user whose document access is restricted, the TEXT of document answers is not
    searched (their questions still are), so a search can never reveal what a source they can no longer open said."""
    terms = search_terms(q)
    params: Dict[str, Any] = {"user": user, "ask_like": ASK_LIKE, "chat_like": CHAT_LIKE, "pin_like": PIN_LIKE, "ask_answers": scope.unrestricted,
                              "date_from": date_from, "date_to": date_to}
    where = ["cs.user_id = :user",
             f"({_KIND_FILTERS['draft']} OR {_KIND_FILTERS['ask']} OR {_KIND_FILTERS['chat']})",
             "(CAST(:date_from AS timestamptz) IS NULL OR cs.updated_at >= :date_from)",
             "(CAST(:date_to AS timestamptz) IS NULL OR cs.updated_at < :date_to)"]
    if kind in _KIND_FILTERS:
        where.append(_KIND_FILTERS[kind])
    for index, term in enumerate(terms):
        params[f"t{index}"] = f"%{like_escape(term)}%"
        where.append(_term_clause(index))
    clause = " AND ".join(where)
    with session.begin():
        total = session.execute(text(f"SELECT count(*) FROM chat_sessions cs WHERE {clause}"), params).scalar_one()
        rows = session.execute(text(f"""
            SELECT cs.id, cs.title, cs.updated_at,
                   {_KIND_FILTERS['draft']} AS has_draft, {_KIND_FILTERS['ask']} AS has_ask, {_KIND_FILTERS['chat']} AS has_chat,
                   {_KIND_FILTERS['pinned']} AS pinned
            FROM chat_sessions cs WHERE {clause}
            ORDER BY cs.updated_at DESC, cs.id DESC LIMIT :limit OFFSET :offset"""), {**params, "limit": limit, "offset": offset}).mappings().all()
        items = [{"id": str(row["id"]), "title": row["title"], "updated_at": row["updated_at"], "pinned": bool(row["pinned"]),
                  "kinds": [name for name, flag in (("draft", row["has_draft"]), ("ask", row["has_ask"]), ("chat", row["has_chat"])) if flag],
                  "snippet": None, "matched_in": None} for row in rows]
        if terms and items:
            _add_snippets(session, items, terms, scope.unrestricted)
    return items, int(total)


def _add_snippets(session: Session, items: List[dict], terms: List[str], ask_answers: bool) -> None:
    """For the page's conversations: where the search words were found (title, a question or an answer) and the text around the match."""
    rows = session.execute(text("""
        SELECT m.chat_session_id AS cid, m.role,
               CASE WHEN m.role = 'system' THEN m.content::jsonb ->> 'q' ELSE m.content END AS q,
               CASE WHEN m.role = 'system' THEN m.content::jsonb ->> 'a' END AS a,
               (m.role = 'system' AND m.content LIKE :ask_like) AS is_ask
        FROM chat_messages m
        WHERE m.chat_session_id = ANY(:ids) AND NOT (m.role = 'system' AND m.content LIKE :pin_like)
        ORDER BY m.id"""), {"ids": [uuid.UUID(item["id"]) for item in items], "ask_like": ASK_LIKE, "pin_like": PIN_LIKE}).mappings().all()
    by_chat: Dict[uuid.UUID, List[Tuple[str, Optional[str]]]] = {}
    for row in rows:
        entries = by_chat.setdefault(row["cid"], [])
        if row["role"] == "system":
            entries.append(("question", row["q"]))
            if row["a"] and (ask_answers or not row["is_ask"]):
                entries.append(("answer", row["a"]))
        else:
            entries.append(("question" if row["role"] == "user" else "answer", row["q"]))
    for item in items:
        if any(term in item["title"].replace("_", " ").lower() for term in terms):
            item["matched_in"] = "title"
            continue
        entries = by_chat.get(uuid.UUID(item["id"]), [])
        for place in ("question", "answer"):  # the title wins, then a question, then an answer (the order the screens use)
            snippets = (snippet_around(value, terms) for where, value in entries if where == place and value)
            found = next((snippet for snippet in snippets if snippet), None)
            if found:
                item["matched_in"], item["snippet"] = place, found
                break


# ---- one conversation ------------------------------------------------------------------------------------------------------------------

def allowed_document_ids(scope: AccessScope, document_ids: Iterable[int]) -> Set[int]:
    """Which of these documents the user may still see, by the SAME rule every search uses (access_sql). Fails closed."""
    wanted = set(document_ids)
    if scope.unrestricted or not wanted:
        return wanted
    if scope.denies_everything:
        return set()
    clause, params = access_sql(scope, "c")
    with db() as conn:
        rows = conn.execute(f"SELECT DISTINCT c.document_id FROM document_chunks c WHERE c.document_id = ANY(%(ids)s){clause}",
                            {"ids": sorted(wanted), **params}).fetchall()
    return {row["document_id"] for row in rows}


def hidden_answer(original: dict) -> dict:
    """What a stored answer becomes when one of its sources is no longer open to the user: a refusal, with no text and no citation."""
    return {"answer": None, "status": "insufficient", "confidence": "insufficient", "partial": False, "citations": [],
            "refusal": {"reason": HIDDEN_REASON, "next_steps": []}, "model": None, "trace_id": str(original.get("trace_id") or "")}


def build_turns(messages: Sequence[ChatMessage]) -> List[dict]:
    """Stored rows to turns, oldest first. A drafting question and the assistant reply that follows it form one 'draft' turn. Pin rows and
    anything unreadable are skipped."""
    turns: List[dict] = []
    waiting: Optional[ChatMessage] = None

    def flush_waiting() -> None:
        nonlocal waiting
        if waiting is not None:
            turns.append({"id": f"m{waiting.id}", "kind": "draft", "at": waiting.created_at, "question": waiting.content, "answer": None, "reply": None, "error": None})
            waiting = None

    for message in messages:
        if message.role == "user":
            flush_waiting()
            waiting = message
        elif message.role == "assistant":
            question, at = (waiting.content, waiting.created_at) if waiting is not None else ("", message.created_at)
            turns.append({"id": f"m{message.id}", "kind": "draft", "at": at, "question": question, "answer": None, "reply": message.content, "error": None})
            waiting = None
        elif message.role == "system":
            flush_waiting()
            data = parse_envelope(message.content)
            if data and data["k"] in ("ask", "chat"):
                turns.append({"id": f"m{message.id}", "kind": data["k"], "at": message.created_at, "question": str(data.get("q") or ""),
                              "answer": data.get("ans") if data["k"] == "ask" and isinstance(data.get("ans"), dict) else None,
                              "reply": str(data.get("a") or "") if data["k"] == "chat" else None, "error": None})
    flush_waiting()
    return turns


def apply_access(turns: List[dict], scope: AccessScope) -> List[dict]:
    """Rechecks document access for every stored answer. If ANY cited document is no longer allowed, the whole answer is replaced by a
    refusal (the answer text is made from the documents, so hiding only the quotes would still show them)."""
    cited = {c["document_id"] for t in turns if t["answer"] for c in t["answer"].get("citations") or [] if isinstance(c.get("document_id"), int)}
    allowed = allowed_document_ids(scope, cited)
    for turn in turns:
        answer = turn["answer"]
        if answer and any(c.get("document_id") not in allowed for c in answer.get("citations") or []):
            turn["answer"] = hidden_answer(answer)
    return turns


def get_conversation(session: Session, user: str, chat_id: uuid.UUID, scope: AccessScope) -> dict:
    with session.begin():
        chat = CaseRepository(session).get_chat(user, chat_id)
        if chat is None:
            raise ChatNotFound()
        messages = list(session.execute(select(ChatMessage).where(ChatMessage.chat_session_id == chat.id).order_by(ChatMessage.id)).scalars().all())
        summary = {"id": str(chat.id), "title": chat.title, "updated_at": chat.updated_at, "snippet": None, "matched_in": None,
                   "pinned": any(m.role == "system" and m.content == PIN_EVENT for m in messages)}
    turns = apply_access(build_turns(messages), scope)
    summary["kinds"] = [kind for kind in ("draft", "ask", "chat") if any(t["kind"] == kind for t in turns)]
    summary["turns"] = turns
    return summary


# ---- conversation context (what Claude may be told about the earlier turns of this chat) -------------------------------------------------------

CONTEXT_QUESTION_CHARS = 400
CONTEXT_ANSWER_CHARS = 800
ARTIFACT_FENCE = "```artifact"  # a page, tool, code, diagram, slides, document or email Claude made (see general_chat.ARTIFACT_RULES)
ARTIFACT_CONTEXT_CHARS = 24000  # the newest one is kept whole in the context, so a follow-up can change it


def context_from_turns(turns: Sequence[dict], max_turns: int) -> List[Dict[str, str]]:
    """The last `max_turns` turns as plain user / assistant lines, oldest first. A turn whose answer is hidden (a source is no longer open to the
    user) or was refused keeps only its question: no answer text it could carry is ever passed on."""
    lines: List[Dict[str, str]] = []
    kept = list(turns)[-max_turns:] if max_turns > 0 else []
    newest = max((i for i, turn in enumerate(kept) if ARTIFACT_FENCE in str(turn.get("reply") or "")), default=-1)
    for i, turn in enumerate(kept):
        question = str(turn.get("question") or "").strip()
        answer = turn.get("answer")
        text = answer.get("answer") if turn["kind"] == "ask" and isinstance(answer, dict) else turn.get("reply")
        if question:
            lines.append({"role": "user", "content": question[:CONTEXT_QUESTION_CHARS]})
        if isinstance(text, str) and text.strip():
            lines.append({"role": "assistant", "content": text.strip()[:ARTIFACT_CONTEXT_CHARS if i == newest else CONTEXT_ANSWER_CHARS]})
    return lines


def load_context(session: Session, user: str, chat_id: uuid.UUID, scope: AccessScope, max_turns: int) -> List[Dict[str, str]]:
    """The context of one of the user's own chats ([] for a chat that is not theirs). Reads only the newest rows that can hold a turn (a drafting
    message or an ask / chat record, never a pin, share or read marker) and applies the same document-access recheck as the history screen."""
    with session.begin():
        chat = CaseRepository(session).get_chat(user, chat_id)
        if chat is None:
            return []
        rows = session.execute(select(ChatMessage).where(
            ChatMessage.chat_session_id == chat.id,
            or_(ChatMessage.role != "system", ChatMessage.content.like(ASK_LIKE), ChatMessage.content.like(CHAT_LIKE)),
        ).order_by(ChatMessage.id.desc()).limit(max_turns * 2 + 2)).scalars().all()
    return context_from_turns(apply_access(build_turns(list(reversed(rows))), scope), max_turns)


def recent_context(user: str, conversation_id: Optional[str], scope: AccessScope, max_turns: int) -> List[Dict[str, str]]:
    """The call the answer endpoints make. It NEVER raises (no context just means the question is handled as it is) and logs the kind of failure
    only, never a question or an answer."""
    chat_id = parse_chat_id(conversation_id)
    if chat_id is None or max_turns <= 0:
        return []
    try:
        from app.petition.api.template_deps import session_factory  # the shared SQLAlchemy session factory
        with session_factory()() as session:
            return load_context(session, user, chat_id, scope, max_turns)
    except Exception as error:  # noqa: BLE001
        log.warning("history.context failed error=%s", type(error).__name__)
        return []


# ---- sharing (a read-only link to a snapshot, like the share links of other AI chats) -------------------------------------------------------

class NothingToShare(Exception):
    """The conversation has no question yet."""


def _latest_share(session: Session, chat_id: uuid.UUID) -> Optional[ChatMessage]:
    return session.execute(select(ChatMessage).where(ChatMessage.chat_session_id == chat_id, ChatMessage.role == "system", ChatMessage.content.like(SHARE_LIKE))
                           .order_by(ChatMessage.id.desc()).limit(1)).scalar_one_or_none()


def _share_state(chat_id: uuid.UUID, row: Optional[ChatMessage]) -> dict:
    data = parse_envelope(row.content) if row is not None else None
    if not data or not isinstance(data.get("t"), str):
        return {"shared": False, "token": None, "shared_at": None}
    return {"shared": True, "token": f"{chat_id}.{data['t']}", "shared_at": row.created_at}


def share_status(session: Session, user: str, chat_id: uuid.UUID) -> dict:
    with session.begin():
        chat = CaseRepository(session).get_chat(user, chat_id)
        if chat is None:
            raise ChatNotFound()
        return _share_state(chat.id, _latest_share(session, chat.id))


def create_share(session: Session, user: str, chat_id: uuid.UUID) -> dict:
    """Creates the link, or makes a NEW one (the old link stops working) that shows the conversation as it is now. The share is one 'system' row holding a
    secret and the id of the last message that is included; messages added later are not shown. The secret is random (128 bits) and never guessable."""
    with session.begin():
        repo = CaseRepository(session)
        chat = repo.get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat.id, ChatMessage.role == "system", ChatMessage.content.like(SHARE_LIKE)))
        messages = list(session.execute(select(ChatMessage).where(ChatMessage.chat_session_id == chat.id).order_by(ChatMessage.id)).scalars().all())
        if not build_turns(messages):
            raise NothingToShare()
        row = repo.add_message(chat.id, "system", envelope("share", t=secrets.token_urlsafe(16), upto=str(messages[-1].id)))
        return _share_state(chat.id, row)


def revoke_share(session: Session, user: str, chat_id: uuid.UUID) -> None:
    with session.begin():
        chat = CaseRepository(session).get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat.id, ChatMessage.role == "system", ChatMessage.content.like(SHARE_LIKE)))


def owner_scope(username: str) -> AccessScope:
    """The document access of the person who shared (their rules decide which answers may be shown). An owner that no longer exists gets nothing."""
    from app.api.auth import USERS  # imported here: the auth module reads the environment when it is first loaded
    from app.search.access import scope_for_user
    user = USERS.get(username)
    return scope_for_user({"username": username, "role": user["role"]}) if user else AccessScope()


def public_answer(answer: dict) -> dict:
    """A stored answer as a stranger may see it: the text and the NAMES of the sources (document number, pages, section). No quote of any document, no chunk,
    no trace or model detail."""
    return {"answer": answer.get("answer"), "opinion": bool(answer.get("opinion")), "status": answer.get("status"), "confidence": answer.get("confidence"),
            "partial": bool(answer.get("partial")), "refusal": answer.get("refusal"), "model": None, "trace_id": "", "from_cache": False,
            "citations": [{"marker": c.get("marker", 0), "chunk_id": 0, "document_id": c.get("document_id"), "version": None, "page_start": c.get("page_start"),
                           "page_end": c.get("page_end"), "section": c.get("section"), "quotes": [], "found_by": []}
                          for c in answer.get("citations") or [] if isinstance(c, dict)]}


def _as_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise ChatNotFound() from None


def get_shared(session: Session, token: str) -> dict:
    """What anyone holding the link sees. Every failure (a malformed token, an unknown chat, a wrong secret, a stopped share) is the same ChatNotFound."""
    found = TOKEN_PATTERN.match(token or "")
    if not found:
        raise ChatNotFound()
    chat_id, secret = uuid.UUID(found.group(1)), found.group(2)
    with session.begin():
        chat = session.get(ChatSession, chat_id)
        row = _latest_share(session, chat_id) if chat is not None else None
        data = parse_envelope(row.content) if row is not None else None
        if chat is None or not data or not isinstance(data.get("t"), str) or not isinstance(data.get("upto"), str) \
                or not hmac.compare_digest(data["t"].encode(), secret.encode()):
            raise ChatNotFound()
        messages = list(session.execute(select(ChatMessage).where(ChatMessage.chat_session_id == chat_id, ChatMessage.id <= _as_uuid(data["upto"]))
                                        .order_by(ChatMessage.id)).scalars().all())
        title, owner, shared_at = chat.title, chat.user_id, row.created_at
    turns = apply_access(build_turns(messages), owner_scope(owner))
    return {"title": title, "shared_at": shared_at,
            "turns": [{"id": f"t{index}", "kind": t["kind"], "at": t["at"], "question": t["question"], "reply": t["reply"], "error": None,
                       "answer": public_answer(t["answer"]) if t["answer"] else None} for index, t in enumerate(turns)]}
