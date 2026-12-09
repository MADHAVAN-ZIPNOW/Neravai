"""Documents a user attaches inside a chat (PBI 1939), ChatGPT / Claude style: the file is read straight away and its text is kept in
the server's memory for this chat only, so follow-up questions are answered from it by Claude.

Nothing here touches the ingestion pipeline, the database tables of documents, chunks or embeddings, or the disk. The file is read from the
request, the text is extracted (OCR for scans) and the bytes are dropped. The text lives only in this process and expires after a few hours
without use, so a restart or the timeout simply means the user attaches the file again. Every lookup is limited to the caller's own chat.
Nothing here logs file names or text."""
import hashlib
import logging
import threading
import time
from datetime import datetime, timezone
import uuid
from typing import BinaryIO, Dict, List, Optional, Tuple

from app.db.connection import db
from app.db.usage_repo import record_event
from app.petition.builder.extract import UnsupportedFile, detect_kind, extract
from app.services import chat_upload_rules as rules

log = logging.getLogger("app.chat_uploads")

MAX_DOC_CHARS = 150_000      # text kept per document; the rest is cut and the user is told
IDLE_SECONDS = 6 * 3600      # a chat's documents are forgotten after this long without an upload or a question
MAX_CHATS_HELD = 200         # at most this many chats hold documents at once; the longest idle is dropped first

_lock = threading.Lock()
_held: Dict[Tuple[str, uuid.UUID], dict] = {}   # (username, chat_id) -> {"docs": [...], "touched": monotonic seconds}
_next_id = 0


class ChatNotFound(Exception):
    pass


def _own_chat(username: str, chat_id: uuid.UUID) -> None:
    with db() as conn:
        if conn.execute("SELECT 1 FROM chat_sessions WHERE id = %s AND user_id = %s", (chat_id, username)).fetchone() is None:
            raise ChatNotFound()


def _forget_stale(now: float) -> None:
    """Called with the lock held: drops chats idle too long, then the longest idle ones above the cap."""
    for key in [k for k, v in _held.items() if now - v["touched"] > IDLE_SECONDS]:
        del _held[key]
    for key in sorted(_held, key=lambda k: _held[k]["touched"])[:max(0, len(_held) - MAX_CHATS_HELD)]:
        del _held[key]


def _bucket(username: str, chat_id: uuid.UUID, create: bool = False) -> Optional[dict]:
    """The chat's holder (lock held by the caller); marks it as just used."""
    now = time.monotonic()
    _forget_stale(now)
    key = (username, chat_id)
    holder = _held.get(key)
    if holder is None and create:
        holder = _held[key] = {"docs": [], "touched": now}
    if holder is not None:
        holder["touched"] = now
    return holder


def _read_limited(stream: BinaryIO) -> bytes:
    limit, parts, size = rules.max_bytes(), [], 0
    while chunk := stream.read(1024 * 1024):
        size += len(chunk)
        if size > limit:
            raise rules.too_large()
        parts.append(chunk)
    if size == 0:
        raise rules.empty_file()
    return b"".join(parts)


def save_upload(username: str, chat_id: uuid.UUID, file_name: Optional[str], stream: BinaryIO) -> dict:
    """Checks the file, reads its text and keeps the text for this chat. Raises ChatNotFound or rules.Rejection; a refused file leaves nothing."""
    name, _extension = rules.check_name_and_type(file_name)
    _own_chat(username, chat_id)
    data = _read_limited(stream)
    file_hash = hashlib.sha256(data).hexdigest()
    with _lock:
        holder = _bucket(username, chat_id)
        docs = holder["docs"] if holder else []
        if len(docs) >= rules.MAX_FILES_PER_CHAT:
            raise rules.chat_full()
        if any(d["file_hash"] == file_hash for d in docs):
            raise rules.duplicate()
    try:
        kind = detect_kind(data)  # the real type from the bytes, not the extension
        if kind not in rules.TYPE_LABELS:
            raise rules.Rejection(415, "type", rules.rules()["messages"]["type"])
        document = extract(data)
    except UnsupportedFile as error:
        raise rules.content_mismatch(str(error).rstrip(".")) from None
    except rules.Rejection:
        raise
    except Exception as error:  # noqa: BLE001 - an encrypted, damaged or odd file: one clear message, no details
        log.warning("chat attachment could not be read error=%s", type(error).__name__)
        raise rules.content_mismatch("it could not be read; it may be encrypted or damaged") from None
    text = "\n".join(p.text for p in document.paras).strip()
    cut = len(text) > MAX_DOC_CHARS
    notes = list(document.warnings)
    if cut:
        notes.append(f"Only the first {MAX_DOC_CHARS:,} characters are used; the rest of this document is not read.")
    global _next_id
    with _lock:
        holder = _bucket(username, chat_id, create=True)
        if len(holder["docs"]) >= rules.MAX_FILES_PER_CHAT:
            raise rules.chat_full()
        if any(d["file_hash"] == file_hash for d in holder["docs"]):
            raise rules.duplicate()
        _next_id += 1
        holder["docs"].append({"id": _next_id, "file_name": name, "file_type": kind, "size_bytes": len(data), "file_hash": file_hash,
                               "text": text[:MAX_DOC_CHARS], "note": " ".join(notes) or None, "questions": 0, "last_asked_at": None,
                               "created_at": datetime.now(timezone.utc).isoformat()})
        new_id = _next_id
    record_event(username, "document_used", label="Uploaded a document")
    log.info("chat attachment kept chat_id=%s type=%s size=%s chars=%s cut=%s", chat_id, kind, len(data), min(len(text), MAX_DOC_CHARS), cut)
    return {"id": new_id, "file_name": name}


def _describe(doc: dict) -> dict:
    """The document for the screen. It is read the moment it is attached, so it is always ready."""
    return {"id": doc["id"], "file_name": doc["file_name"], "file_type": doc["file_type"], "size_bytes": doc["size_bytes"],
            "created_at": doc["created_at"], "questions": doc["questions"], "last_asked_at": doc["last_asked_at"],
            "status": "ready", "stage": "Ready to ask", "progress": 100, "message": doc["note"]}


def list_uploads(username: str, chat_id: uuid.UUID) -> List[dict]:
    _own_chat(username, chat_id)
    with _lock:
        holder = _bucket(username, chat_id)
        return [_describe(d) for d in holder["docs"]] if holder else []


def documents_for_prompt(username: str, chat_id: uuid.UUID) -> List[Tuple[str, str]]:
    """(file name, text) of each document attached to the caller's own chat, oldest first. Empty when none (or they expired)."""
    _own_chat(username, chat_id)
    with _lock:
        holder = _bucket(username, chat_id)
        return [(d["file_name"], d["text"]) for d in holder["docs"]] if holder else []


def record_question(username: str, chat_id: uuid.UUID) -> None:
    """Counts one question against the chat's documents (a number only: never the question or the answer)."""
    with _lock:
        holder = _bucket(username, chat_id)
        for doc in (holder["docs"] if holder else []):
            doc["questions"] += 1
            doc["last_asked_at"] = datetime.now(timezone.utc).isoformat()
    record_event(username, "document_used", label="Asked about an uploaded document")
