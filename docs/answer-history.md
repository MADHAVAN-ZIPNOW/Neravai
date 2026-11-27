# Answer History

Every conversation (document Q&A, general Claude chat, petition drafting, or a mix) is a **chat** the user already owns. History is stored in the
existing `chat_sessions` / `chat_messages` tables (and the `cases` row every chat already has). There is no table of its own and no migration.

## How each kind is saved

| Kind | Stored as |
|---|---|
| `draft` | the plain `user` / `assistant` messages the drafting assistant already writes (unchanged) |
| `ask` | one `chat_messages` row, role `system`, JSON `{"v":1,"k":"ask","q":question,"a":answer text,"ans":the complete answer with its citations}` |
| `chat` | one `system` row, `{"v":1,"k":"chat","q":message,"a":reply}` |
| pin | a `system` row `{"v":1,"k":"pin","pinned":true}`; a conversation is pinned while it exists |
| rename | `chat_sessions.title` |

The drafting assistant never writes role `system`, and `CaseRepository.list_messages` leaves those rows out, so they never reach the petition
screen, Claude's petition prompt or fact extraction. A fresh chat ("New chat") is named after its first question.

The client sends the chat id as `conversation_id` on `POST /api/v1/rag/answers` and `POST /api/chat/reply`; the server saves the turn
(fresh answers and cache hits alike). Saving never raises and never logs question or answer text: a failure only logs `history.save failed kind=… error=…`.
`POST /api/v1/history` starts a conversation (the existing chat creation, which reuses an empty chat), for callers that have none.

## API (`/api/v1/history`, any signed-in user including viewers; a stranger's id is 404)

* `GET ?q=&filter=all|ask|chat|draft|pinned&from=&to=&limit=1..200&offset=` → `{items: [{id, title, kinds, pinned, updated_at, snippet, matched_in}], total}`
  Newest activity first. Every search word must be found (in the title, a drafting message, or a saved question or answer); filters and the
  date range (`from` inclusive, `to` exclusive, ISO instants) must all hold. A mixed conversation matches every kind it contains.
* `POST` → `201 {id, title}`
* `GET /{id}` → the summary plus `turns: [{id, kind, at, question, answer, reply, error}]`, oldest first
* `PATCH /{id}` `{title?, pinned?}` → the summary
* `DELETE /{id}` → 204

## Delete

Deletes the chat and its messages. The case is deleted too **only** when it is blank (no template, petition type, facts, field values or generated
petition) and no other chat uses it. A case with facts or a generated petition is always kept.

## Citations and document access

The complete answer (document ids, pages, sections, quotes) is stored. On every read the user's access is rechecked with the same rule every search uses
(`scope_for_user` / `access_sql`): if any cited document is no longer allowed, the whole answer is replaced by a refusal (the text is made from the
documents). For a user with restricted access the text of document answers is not searched (their questions still are). The quoted source text
and the storage format are never searched. Sharing is not implemented.
