# Upload a document and ask a question (PBI 1939)

A signed-in user (admin or uploader) uploads a document inside a chat, waits until it is processed, then asks questions that are
answered only from it. The upload reuses the normal ingestion pipeline; nothing new reads or indexes text.

## Rules (task 1983)

Defined once in `backend/app/services/chat_upload_rules.py`; the screen reads them from `GET /api/chat-uploads/rules`.

| Rule | Value |
|---|---|
| Accepted types | PDF, Word (.docx, .doc), OpenDocument text (.odt), rich text (.rtf), plain text (.txt), scanned images (.jpg, .jpeg, .png, .tif, .tiff) |
| Maximum size | 20 MB per file (`CHAT_UPLOAD_MAX_MB` changes it) |
| Documents per chat | 10 |
| Real type | Checked from the file's bytes, not its name. A renamed file, an encrypted or damaged PDF is refused |
| Same file twice in a chat | Refused |

Rejection messages (HTTP status): unsupported type "This file type is not supported. Upload one of: ..." (415); too big "The file is
larger than 20 MB..." (413); empty (422); content does not match / encrypted / damaged (422); chat full or duplicate (409).

## Flow

1. `POST /api/chats/{chat_id}/documents` (multipart) checks the rules and that the chat is the caller's own, writes the file to
   `incoming/chat-uploads/<user>/<chat>/<key>/<name>` (via a temporary file, so the watcher never sees half a file) and records a
   `chat_uploads` row.
2. The watcher and worker ingest it like any case file (extract, OCR if scanned, chunk, embed, index).
3. `GET /api/chats/{chat_id}/documents` returns each document with `status` (`waiting`, `processing`, `ready`, `failed`), a stage
   text, progress and, when it failed, a plain message. The screen polls while any is running.
4. A question is sent to `POST /api/v1/rag/answers` with `options.chat_id`. The server replaces the document filter with the ready
   documents of that chat (404 for a chat that is not the caller's, 409 while none is ready).
5. `chat_upload_questions` links each such question to the uploads it was limited to (ids and outcome only, never the question or the
   answer). The document list shows the number of questions asked.

## Routing by the user's query (task 1986)

`POST /api/chat/intent` takes `has_documents`. With a ready document in the chat, a message about "this document", a summary request
or any question that is not plain general knowledge goes to the document answer. Greetings, general legal questions and petition
drafting are routed as before. The "Answer only from these documents" switch turns the limit off.

## Access (who can see an uploaded document)

* Uploads live under `chat-uploads/<user>/`. `AccessScope.private_owner` (set for every signed-in user, admin too) hides every other
  user's `chat-uploads/` folder in all searches, the answer citation check and the knowledge graph reader.
* A chat question can only be limited to documents of the caller's own chat.
* The cache key includes the owner, so a cached answer is never shared across users.
* Not covered: the admin dashboard lists (`/api/documents`) still show all ingested files, as they do today.

## Usage tracking (task 2065)

An upload and a question about an uploaded document each add a `document_used` usage event with a fixed label ("Uploaded a document",
"Asked about an uploaded document"); the question also counts as `question_asked`. They show in the usage dashboard's Documents count
and recent activity. No file name or question text is stored.

## Not done yet

* No delete button for an uploaded document.
* The question and answer text are not stored on the server (the existing chat design); the link kept is the document list and the
  per-document question count.
