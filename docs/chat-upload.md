# Attach a document and ask a question (PBI 1939)

A signed-in user (admin or uploader) attaches a document inside a chat and asks about it, as in ChatGPT or Claude: "summarise this", "what
is the hearing date?". Claude answers from the document's text. This is a chat feature only: **the document does not go through the
ingestion pipeline, is not saved in the database (no documents, chunks or embeddings), is not written to disk and is not searched.**

## How it works

1. `POST /api/chats/{chat_id}/documents` (multipart) checks the rules and that the chat is the caller's own, reads the file in memory
   (OCR for scans), keeps the extracted **text** for that chat in the server's memory and drops the file. The document is ready as soon
   as the request returns.
2. `GET /api/chats/{chat_id}/documents` lists the chat's documents (`status` is always `ready`, plus a note when the text was cut or
   read by OCR).
3. A question goes to `POST /api/chat/reply` with `chat_id`. The server puts the chat's documents into Claude's prompt (as material to
   read, not instructions), together with the recent conversation, and returns Claude's answer. With `chat_id`, **web search is off** so
   nothing from a client's document can reach a search query.
4. Routing (`POST /api/chat/intent` with `has_documents`) is unchanged: with a document attached, "this document", a summary request or
   any question that is not plain general knowledge goes to the document answer; greetings, general legal questions and petition
   drafting go where they went before. "Answer only from these documents" off sends questions to the case-document search again.

## Memory and expiry

* Text is kept per (user, chat) in this server process only. It is forgotten after 6 hours without an upload or a question, and when
  the server restarts: the user attaches the file again (a question then gets a clear 409 saying so).
* Up to 150,000 characters per document are kept (the user sees a note when a document is cut) and up to 300,000 characters in one prompt.
* At most 200 chats hold documents at once; the longest idle is dropped first.
* This works with one API process (as `docker-compose.yml` runs it). With several API processes, each would need to see the same chat
  (sticky sessions) or the text would have to move to a shared cache.

## Rules (task 1983)

Defined once in `backend/app/services/chat_upload_rules.py`; the screen reads them from `GET /api/chat-uploads/rules`.

| Rule | Value |
|---|---|
| Accepted types | PDF, Word (.docx, .doc), OpenDocument text (.odt), rich text (.rtf), plain text (.txt), scanned images (.jpg, .jpeg, .png, .tif, .tiff) |
| Maximum size | 20 MB per file (`CHAT_UPLOAD_MAX_MB` changes it) |
| Documents per chat | 10 |
| Real type | Checked from the file's bytes, not its name. A renamed, encrypted or damaged file, or one with almost no readable text, is refused |
| Same file twice in a chat | Refused |

Rejection messages (HTTP status): unsupported type (415); too big (413); empty (422); content does not match / unreadable (422); chat
full or duplicate (409).

## Privacy

* Only the caller's own chat is read (404 otherwise); another user's documents can never be reached.
* Nothing is stored on disk or in the database, so there is nothing to clean up or leak later. The text sits in memory until it expires.
* Logs hold ids, type, size and counts only: never file names, text, questions or answers.
* The search access rule that hides other users' `chat-uploads/` folders stays in place (`AccessScope.private_owner`).

## Usage tracking (task 2065)

An upload and a question about an attached document each add a `document_used` usage event with a fixed label ("Uploaded a document",
"Asked about an uploaded document"); the question also counts as `question_asked`. They show in the usage dashboard's Documents count and
recent activity. No file name or question text is stored.

## Not done yet

* No delete button for an attached document (it expires on its own).
* The `chat_uploads` and `chat_upload_questions` tables from migration 0014 are no longer used. They are left in place (empty); drop
  them in a later migration if the team agrees.
* The question and answer text are not stored on the server (the existing chat design).
