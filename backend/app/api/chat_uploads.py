"""Documents uploaded in a chat (PBI 1939): upload one, list a chat's documents with their progress, read the rules.
A user sees and uses only the documents of their own chats. The answer itself comes from POST /api/v1/rag/answers with options.chat_id."""
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.auth import require_upload
from app.services import chat_upload_rules as rules
from app.services import chat_uploads

router = APIRouter(prefix="/api", tags=["chat-uploads"])


@router.get("/chat-uploads/rules")
def upload_rules(user: dict = Depends(require_upload)) -> dict:
    return rules.rules()


@router.post("/chats/{chat_id}/documents", status_code=201)
def upload_document(chat_id: uuid.UUID, file: UploadFile = File(...), user: dict = Depends(require_upload)) -> dict:
    try:
        return chat_uploads.save_upload(user["username"], chat_id, file.filename, file.file)
    except chat_uploads.ChatNotFound:
        raise HTTPException(404, "chat not found")
    except rules.Rejection as rejection:
        raise HTTPException(rejection.status, rejection.message)


@router.get("/chats/{chat_id}/documents")
def list_documents(chat_id: uuid.UUID, user: dict = Depends(require_upload)) -> dict:
    try:
        return {"items": chat_uploads.list_uploads(user["username"], chat_id)}
    except chat_uploads.ChatNotFound:
        raise HTTPException(404, "chat not found")
