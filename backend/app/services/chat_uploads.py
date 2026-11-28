"""Documents a user uploads inside a chat (PBI 1939). The file goes into the normal ingestion pipeline (incoming/ -> watcher -> worker);
this module only validates, stores, links the file to its chat and owner, and reports its progress. Every query is limited to the caller's
own chats. Nothing here logs file names or text."""
import hashlib
import logging
import os
import re
import shutil
import uuid
from typing import BinaryIO, Dict, List, Optional

from app.core.fsutil import data_dir
from app.db.connection import db
from app.db.usage_repo import record_event
from app.pipeline.errors import PermanentError
from app.pipeline.filetype import detect_type
from app.services import chat_upload_rules as rules

log = logging.getLogger("app.chat_uploads")
TERMINAL_OK = ("COMPLETED", "COMPLETED_WITH_WARNINGS")
TERMINAL_BAD = ("FAILED", "DEAD_LETTER", "SUPERSEDED", "ARCHIVED")
STAGES = ("DETECTED", "VALIDATING", "QUEUED", "EXTRACTING", "OCR_RUNNING", "OCR_REVIEW", "CLEANING", "LAYOUT_PROCESSING",
          "STRUCTURING", "CHUNKING", "EMBEDDING", "INDEXING", "ACCEPTANCE_TESTING")
STAGE_TEXT = {"EXTRACTING": "Reading the text", "OCR_RUNNING": "Reading scanned pages", "CHUNKING": "Preparing for search",
              "EMBEDDING": "Preparing for search", "INDEXING": "Preparing for search", "ACCEPTANCE_TESTING": "Final checks"}
REL_PATH_MATCH = "replace(meta->>'rel_path', chr(92), '/') = %s"


class ChatNotFound(Exception):
    pass


def user_slug(username: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", username.lower()).strip("-") or "user"


def private_prefix(username: str) -> str:
    """The folder (lower case, as the index stores it) that holds this user's uploads: nobody else's search sees it."""
    return f"{rules.FOLDER}/{user_slug(username)}"


def _own_chat(conn, username: str, chat_id: int) -> None:
    row = conn.execute("SELECT 1 FROM chat_sessions WHERE id = %s AND user_id = %s", (chat_id, username)).fetchone()
    if row is None:
        raise ChatNotFound()


def save_upload(username: str, chat_id: int, file_name: Optional[str], stream: BinaryIO) -> dict:
    """Checks, stores and registers one file. Raises ChatNotFound or rules.Rejection; a refused file leaves nothing behind."""
    name, _extension = rules.check_name_and_type(file_name)
    with db() as conn:
        _own_chat(conn, username, chat_id)
        count = conn.execute("SELECT count(*) AS n FROM chat_uploads WHERE chat_session_id = %s", (chat_id,)).fetchone()["n"]
        if count >= rules.MAX_FILES_PER_CHAT:
            raise rules.chat_full()
    temp_dir = os.path.join(data_dir("chat-upload-tmp"), uuid.uuid4().hex)
    os.makedirs(temp_dir, exist_ok=True)
    temp = os.path.join(temp_dir, name)
    try:
        digest, size, limit = hashlib.sha256(), 0, rules.max_bytes()
        with open(temp, "wb") as out:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise rules.too_large()
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise rules.empty_file()
        kind, problem = detect_type(temp)  # the real type from the bytes, not the extension
        if problem:
            raise rules.content_mismatch("its content does not match its type, or it is encrypted or damaged")
        if kind not in rules.TYPE_LABELS:
            raise rules.Rejection(415, "type", rules.rules()["messages"]["type"])
        if kind == "pdf":
            from app.pipeline.intake_stage import check_pdf_openable  # late: pulls in the queue and image-hold modules
            try:
                check_pdf_openable(temp)
            except PermanentError as error:
                raise rules.content_mismatch(str(error))
        file_hash = digest.hexdigest()
        rel_path = f"{private_prefix(username)}/{chat_id}/{uuid.uuid4().hex[:10]}/{name}"
        with db() as conn:
            _own_chat(conn, username, chat_id)
            if conn.execute("SELECT 1 FROM chat_uploads WHERE chat_session_id = %s AND file_hash = %s", (chat_id, file_hash)).fetchone():
                raise rules.duplicate()
            row = conn.execute(
                "INSERT INTO chat_uploads (chat_session_id, username, file_name, file_type, size_bytes, file_hash, rel_path) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id", (chat_id, username, name, kind, size, file_hash, rel_path)).fetchone()
        target = os.path.join(data_dir("incoming"), rel_path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(temp, target + ".part")  # the watcher ignores .part, so it never reads a half-written file
        os.replace(target + ".part", target)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    record_event(username, "document_used", label="Uploaded a document")
    log.info("chat upload accepted chat_id=%s upload_id=%s type=%s size=%s", chat_id, row["id"], kind, size)
    return {"id": row["id"], "file_name": name}


def _describe(conn, row: dict) -> dict:
    """The upload's state for the screen: waiting | processing | ready | failed, with a progress number and a plain message."""
    base = {"id": row["id"], "file_name": row["file_name"], "file_type": row["file_type"], "size_bytes": row["size_bytes"],
            "created_at": row["created_at"], "questions": row["questions"], "last_asked_at": row["last_asked_at"],
            "document_id": row["document_id"], "status": "waiting", "stage": "Waiting to start", "progress": 2, "message": None}
    job = conn.execute(f"SELECT id, status, error_message FROM ingestion_jobs WHERE {REL_PATH_MATCH} ORDER BY id DESC LIMIT 1",
                       (row["rel_path"],)).fetchone()
    if job is None:
        return base
    status = job["status"]
    if status in TERMINAL_OK:
        version = conn.execute(
            "SELECT v.document_id, v.version_status, (SELECT count(*) FROM document_chunks c WHERE c.document_version_id = v.id "
            "AND c.embedding_model_version NOT LIKE '%%~staging%%') AS chunks FROM document_versions v WHERE v.file_hash = %s",
            (row["file_hash"],)).fetchone()
        if version and version["chunks"] > 0 and version["version_status"] in ("ACTIVE", "PROCESSING"):
            if row["document_id"] != version["document_id"]:
                conn.execute("UPDATE chat_uploads SET document_id = %s WHERE id = %s", (version["document_id"], row["id"]))
            return {**base, "status": "ready", "stage": "Ready to ask", "progress": 100, "document_id": version["document_id"]}
        event = conn.execute("SELECT message FROM job_events WHERE job_id = %s AND message IS NOT NULL ORDER BY id DESC LIMIT 1",
                             (job["id"],)).fetchone()
        reason = (event or {}).get("message") or "no readable text was found"
        return {**base, "status": "failed", "stage": "Could not be read", "progress": 100,
                "message": f"This document could not be used: {reason[:200]}"}
    if status in TERMINAL_BAD:
        detail = (job["error_message"] or "processing failed")[:200]
        return {**base, "status": "failed", "stage": "Could not be read", "progress": 100,
                "message": f"This document could not be processed: {detail}"}
    index = STAGES.index(status) if status in STAGES else 0
    return {**base, "status": "processing", "stage": STAGE_TEXT.get(status, "Processing"), "progress": 5 + int(90 * index / len(STAGES))}


UPLOAD_SQL = (
    "SELECT u.*, (SELECT count(*) FROM chat_upload_questions q WHERE q.upload_id = u.id) AS questions, "
    "(SELECT max(q.created_at) FROM chat_upload_questions q WHERE q.upload_id = u.id) AS last_asked_at "
    "FROM chat_uploads u WHERE u.chat_session_id = %s AND u.username = %s ORDER BY u.id")


def list_uploads(username: str, chat_id: int) -> List[dict]:
    with db() as conn:
        _own_chat(conn, username, chat_id)
        return [_describe(conn, row) for row in conn.execute(UPLOAD_SQL, (chat_id, username)).fetchall()]


def ready_documents(username: str, chat_id: int) -> Dict[int, dict]:
    """document id -> upload, for the ready uploads of the caller's own chat: the only documents a chat question may be limited to."""
    return {u["document_id"]: u for u in list_uploads(username, chat_id) if u["status"] == "ready" and u["document_id"]}


def record_question(username: str, chat_id: int, document_ids: List[int], cited_ids: set, trace_id: str, status: str) -> None:
    """Links one asked question to the uploads it was limited to (ids and outcome only: never the question or the answer). Best effort."""
    try:
        with db() as conn:
            rows = conn.execute("SELECT id, document_id FROM chat_uploads WHERE chat_session_id = %s AND username = %s "
                                "AND document_id = ANY(%s)", (chat_id, username, document_ids)).fetchall()
            for row in rows:
                conn.execute("INSERT INTO chat_upload_questions (upload_id, chat_session_id, username, trace_id, answer_status, cited) "
                             "VALUES (%s, %s, %s, %s, %s, %s)", (row["id"], chat_id, username, trace_id, status, row["document_id"] in cited_ids))
        record_event(username, "document_used", label="Asked about an uploaded document")
    except Exception as error:  # noqa: BLE001 - the answer was already given
        log.warning("could not record the question link: %s", type(error).__name__)
