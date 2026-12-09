"""The rules for a document uploaded in the chat (what is accepted, how big, what the user is told when it is not).

One place for every number and every message, so the screen, the API and the documentation agree. The screen reads the rules from
GET /api/chat-uploads/rules and never hard-codes them. See docs/chat-upload.md.
"""
import os
from typing import Dict, Optional

# extension -> the type detected from the file's real bytes (app.petition.builder.extract.detect_kind). Only types that can be read as text.
ACCEPTED: Dict[str, str] = {
    ".pdf": "pdf", ".docx": "docx", ".doc": "doc", ".odt": "odt", ".rtf": "rtf", ".txt": "txt",
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".tif": "image", ".tiff": "image",
}
TYPE_LABELS = {"pdf": "PDF", "docx": "Word (.docx)", "doc": "Word (.doc)", "odt": "OpenDocument text", "rtf": "Rich text",
               "txt": "Plain text", "image": "Scanned image (JPG, PNG, TIFF)"}
DEFAULT_MAX_MB = 20
MAX_FILES_PER_CHAT = 10
FOLDER = "chat-uploads"  # the folder the earlier pipeline-based upload used; the access rule still hides it from other users


class Rejection(Exception):
    """An upload that is refused: an HTTP status and a message the user can act on."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def max_bytes() -> int:
    try:
        megabytes = int(os.environ.get("CHAT_UPLOAD_MAX_MB", DEFAULT_MAX_MB))
    except ValueError:
        megabytes = DEFAULT_MAX_MB
    return max(1, megabytes) * 1024 * 1024


def accepted_extensions() -> str:
    return ", ".join(sorted(ACCEPTED))


def rules() -> dict:
    """What the screen shows and checks before it sends anything."""
    limit = max_bytes()
    return {
        "extensions": sorted(ACCEPTED),
        "types": [{"extension": ext, "label": TYPE_LABELS[kind]} for ext, kind in sorted(ACCEPTED.items())],
        "max_bytes": limit,
        "max_mb": limit // (1024 * 1024),
        "max_files_per_chat": MAX_FILES_PER_CHAT,
        "messages": {
            "type": f"This file type is not supported. Upload one of: {accepted_extensions()}.",
            "size": f"The file is larger than {limit // (1024 * 1024)} MB. Upload a smaller file.",
        },
    }


def check_name_and_type(file_name: Optional[str]) -> tuple:
    """(clean name, extension). Raises Rejection for a missing name or an unsupported type."""
    name = os.path.basename((file_name or "").replace("\\", "/")).strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')[:150].strip(" .")
    if not name or name.startswith("."):
        raise Rejection(422, "no_name", "The file has no usable name. Rename it and try again.")
    extension = os.path.splitext(name)[1].lower()
    if extension not in ACCEPTED:
        raise Rejection(415, "type", rules()["messages"]["type"])
    return name, extension


def too_large() -> Rejection:
    return Rejection(413, "size", rules()["messages"]["size"])


def empty_file() -> Rejection:
    return Rejection(422, "empty", "The file is empty. Choose a file that has content.")


def content_mismatch(problem: str) -> Rejection:
    return Rejection(422, "content", f"The file could not be accepted: {problem}.")


def chat_full() -> Rejection:
    return Rejection(409, "limit", f"A chat can hold {MAX_FILES_PER_CHAT} documents. Start a new chat for more.")


def duplicate() -> Rejection:
    return Rejection(409, "duplicate", "This document is already uploaded in this chat.")
