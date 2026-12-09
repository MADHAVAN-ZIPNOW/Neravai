"""Notifications on the EXISTING chat tables (no migration, no new table or column).

A notification is a conversation of the signed-in user with a saved answer; there is one per conversation, showing its LATEST question and an
answer preview. Read or unread is one 'system' row per conversation: {"v":1,"k":"seen","upto":<id of the newest message the user has seen>}.

Baseline: `answer_history.save_turn` writes that row the first time an answer is saved in a conversation, with upto = the newest message before
it. So a conversation that already existed before this feature has NO seen row: it is read and is not a notification. The first answer saved
after the rollout leaves a row behind it and is unread. Conversations without a seen row are never listed and never changed here.

A conversation is unread while its newest ask/chat row is newer than `upto`. Opening it, or clicking its notification, moves `upto` up.
The previews are rechecked against the user's document access on every read (the same rule Answer History uses), and nothing here logs a
question, an answer or a title. Seen rows never reach Answer History turns, search or shared links (they are not 'ask' or 'chat' rows).
"""
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.petition.db.case_models import ChatMessage
from app.petition.db.case_repository import CaseRepository
from app.petition.services.chat_service import ChatNotFound
from app.search.access import AccessScope
from app.services import answer_history as h
from app.services import legal_issues

MAX_ITEMS = 50
QUESTION_CHARS = 200
PREVIEW_CHARS = 160

# One row per conversation that has a saved answer AND a seen row; `unread` compares the newest answer with `upto`.
_ROWS = """
WITH marks AS (
  SELECT m.chat_session_id AS cid,
         (array_agg(m.id ORDER BY m.id DESC) FILTER (WHERE m.content LIKE :ask OR m.content LIKE :chat))[1] AS last_id,
         (array_agg(m.id ORDER BY m.id DESC) FILTER (WHERE m.content LIKE :seen))[1] AS seen_id
  FROM chat_messages m JOIN chat_sessions cs ON cs.id = m.chat_session_id
  WHERE cs.user_id = :user AND m.role = 'system'
  GROUP BY m.chat_session_id),
state AS (
  SELECT k.cid, k.last_id,
         k.last_id > coalesce(CAST(substring(sm.content from '"upto":"([0-9a-fA-F-]{36})"') AS uuid), CAST('00000000-0000-0000-0000-000000000000' AS uuid)) AS unread
  FROM marks k JOIN chat_messages sm ON sm.id = k.seen_id
  WHERE k.last_id IS NOT NULL)
"""
_LIST = _ROWS + """
SELECT s.cid, s.last_id, s.unread, cs.title, am.content, am.created_at,
       count(*) FILTER (WHERE s.unread) OVER () AS unread_total
FROM state s JOIN chat_sessions cs ON cs.id = s.cid JOIN chat_messages am ON am.id = s.last_id
ORDER BY s.last_id DESC LIMIT :limit"""
_UNREAD = _ROWS + "SELECT cid, last_id FROM state WHERE unread ORDER BY last_id DESC"


def _params(user: str) -> Dict[str, Any]:
    return {"user": user, "ask": h.ASK_LIKE, "chat": h.CHAT_LIKE, "seen": h.SEEN_LIKE}


def _short(value: str, limit: int) -> str:
    clean = h.plain(value)
    return clean if len(clean) <= limit else clean[:limit - 1].rstrip() + "…"


def _preview(turn: dict) -> str:
    """The short answer text of one turn: a document answer's text (or the reason it was refused), or a general reply."""
    answer = turn["answer"]
    if answer is not None:
        refusal = answer.get("refusal") or {}
        return _short(str(answer.get("answer") or refusal.get("reason") or ""), PREVIEW_CHARS)
    return _short(turn["reply"] or "", PREVIEW_CHARS)


def list_notifications(session: Session, user: str, scope: AccessScope, limit: int = 20) -> dict:
    """{"items": newest first, "unread": how many conversations are unread (all of them, not only this page)}."""
    with session.begin():
        rows = session.execute(text(_LIST), {**_params(user), "limit": min(max(limit, 1), MAX_ITEMS)}).mappings().all()
    turns: List[dict] = []
    for row in rows:
        data = h.parse_envelope(row["content"]) or {}
        kind = data.get("k") if data.get("k") in ("ask", "chat") else "ask"
        answer = data.get("ans") if kind == "ask" and isinstance(data.get("ans"), dict) else None
        turns.append({"kind": kind, "question": str(data.get("q") or ""), "answer": answer,
                      "reply": str(data.get("a") or "") if kind == "chat" else None})
    h.apply_access(turns, scope)  # an answer with a source the user can no longer open becomes a refusal: no text of it is shown
    items = []
    for row, turn in zip(rows, turns):
        hidden = turn["answer"] is not None and turn["answer"].get("status") == "insufficient" and \
            (turn["answer"].get("refusal") or {}).get("reason") == h.HIDDEN_REASON
        items.append({"id": str(row["cid"]), "title": row["title"], "kind": turn["kind"], "question": _short(turn["question"], QUESTION_CHARS),
                      "preview": h.HIDDEN_REASON if hidden else _preview(turn), "hidden": hidden, "at": row["created_at"], "unread": bool(row["unread"])})
    chat_unread = int(rows[0]["unread_total"]) if rows else 0
    updates, update_unread = legal_issues.list_updates(user, limit)  # legal-issue developments (global rows, read state per user)
    merged = sorted(items + updates, key=lambda item: item["at"], reverse=True)[:min(max(limit, 1), MAX_ITEMS)]
    return {"items": merged, "unread": chat_unread + update_unread}


def unread_count(session: Session, user: str) -> int:
    with session.begin():
        chats = len(session.execute(text(_UNREAD), _params(user)).all())
    return chats + legal_issues.list_updates(user, 0)[1]


def _move_marker(session: Session, repo: CaseRepository, chat_id: uuid.UUID, upto: uuid.UUID) -> None:
    session.execute(delete(ChatMessage).where(ChatMessage.chat_session_id == chat_id, ChatMessage.role == "system", ChatMessage.content.like(h.SEEN_LIKE)))
    repo.add_message(chat_id, "system", h.envelope("seen", upto=str(upto)))


def _newest_turn(session: Session, chat_id: uuid.UUID) -> Optional[uuid.UUID]:
    rows = session.execute(select(ChatMessage.id).where(
        ChatMessage.chat_session_id == chat_id, ChatMessage.role == "system", ChatMessage.content.like(h.ASK_LIKE) | ChatMessage.content.like(h.CHAT_LIKE)
    ).order_by(ChatMessage.id.desc()).limit(1))
    return rows.scalar_one_or_none()


def mark_read(session: Session, user: str, chat_id: uuid.UUID) -> None:
    """The user has seen this conversation up to its newest answer. Another user's id is 'not found'. A conversation with no seen row (it
    predates Notifications, or has no saved answer) is left alone: it stays read and out of the list. Marking twice changes nothing."""
    with session.begin():
        repo = CaseRepository(session)
        chat = repo.get_chat(user, chat_id, lock=True)
        if chat is None:
            raise ChatNotFound()
        marker = session.execute(select(ChatMessage.content).where(ChatMessage.chat_session_id == chat.id, ChatMessage.role == "system",
                                                                   ChatMessage.content.like(h.SEEN_LIKE)).order_by(ChatMessage.id.desc()).limit(1)).scalar_one_or_none()
        newest = _newest_turn(session, chat.id)
        if marker is None or newest is None:
            return
        upto = (h.parse_envelope(marker) or {}).get("upto")
        seen = h.parse_chat_id(upto) if isinstance(upto, str) else None
        if seen is None or seen < newest:  # already read: nothing is written
            _move_marker(session, repo, chat.id, newest)


def mark_all_read(session: Session, user: str) -> None:
    legal_issues.mark_all_read(user)
    with session.begin():
        repo = CaseRepository(session)
        for chat_id, newest in session.execute(text(_UNREAD), _params(user)).all():
            if repo.get_chat(user, chat_id, lock=True) is not None:
                _move_marker(session, repo, chat_id, newest)
