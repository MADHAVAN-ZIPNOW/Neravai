"""Reads the text of a file attached in the chat (PDF, Word, text or image scan) so it can be placed in the message box."""
from app.petition.builder.extract import UnsupportedFile, extract

MAX_CHARS = 8000  # same cap as a chat message


class AttachmentError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def read_attachment_text(data: bytes) -> tuple[str, bool]:
    """Returns (text, was_cut). Raises AttachmentError for an unreadable file."""
    try:
        document = extract(data)
    except UnsupportedFile as exc:
        raise AttachmentError(422, str(exc)) from exc
    text = "\n".join(p.text for p in document.paras).strip()
    return text[:MAX_CHARS], len(text) > MAX_CHARS
