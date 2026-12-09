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

## What Claude makes in the chat (Claude Ability)

In the same chat Claude can make a **page, tool or prototype** (one self-contained HTML file), **code**, a **diagram or chart** (one SVG), **slides**, a **document or report** and an **email draft**, and it researches papers with the web tools the chat already has.

- **One block, no new storage.** Each deliverable is ONE fenced block in the normal reply: ```` ```artifact page "Title" ````. It is saved as part of the reply in the existing chat row, so it is found by search, reopens with the conversation and is shared by the existing share link. There is no table, migration or endpoint for it. Rules for Claude are in `general_chat.ARTIFACT_RULES`; the screen is `ui/rich-text.tsx` + `modules/assistant/components/artifact-card.tsx` (pure parts in `lib/artifacts.ts`).
- **Changing it.** A follow-up ("make the button green") is answered with the complete new block. The newest artifact is kept whole in the conversation context (24,000 characters; every other turn keeps the Phase 1 limits) in `general_chat.turn_lines` and `answer_history.context_from_turns`. The router (`chat_intent.py`) treats creation and change requests as chat, shows a turn that holds an artifact by its type only, and has a fixed-rule fallback for when Claude is not available.
- **Downloads.** Pages, tools, code, diagrams and charts download as `.html`, `.svg` or the language's extension from the browser. Slides (`.pptx`) and documents (`.docx`) are made by `POST /api/chat/export` (login required, 200,000 characters at most, a fixed file name, `no-store`, nothing kept or logged) with python-docx and the standard library, so no new dependency. The `.pptx` is written by hand as plain OOXML parts; it passes the package checks in `tests/test_artifact_export.py` but has not been opened in PowerPoint here.
- **Email is a draft.** Nothing sends mail. The card can copy it or open it as a draft in the user's own mail app, which the user sends or not.
- **Running generated code.** Only pages, tools and prototypes run, only in `<iframe sandbox="allow-scripts">` (never `allow-same-origin`), with a content-security policy as the first element of the document: no network, no form post, no frame, no popup, no external file; the page cannot read this app's storage, login or API. A diagram or chart is shown in a frame with no script at all. Code snippets are never run. Nothing is ever opened from a `blob:` address (it would run with this app's origin): downloads only.
- **Shared pages.** On the public share page (`/shared/<token>`) a page or tool does not run until the visitor presses **Run preview**. The token, snapshot and owner checks are the existing ones.
- **Limits.** Edits in the card are not saved back (copy or download them; ask Claude in the chat for a saved change). Pages cannot load libraries, fonts or images from the internet. A page can still freeze its own browser tab with an endless loop (the frame shares the tab's process). A reply that is cut off mid-block is shown as code with a note. Documents, reports and research are written from the conversation and the web, not from the case documents; document answers with checked quotes stay in the Ask Documents path.
- **Research.** `general_chat.WEB_RULES` tells Claude to open papers and PDFs, report methodology, findings and limitations from what it actually read, keep "the source says" apart from "My interpretation", say when only an abstract was reachable, never invent a paper, author or citation, and treat every fetched page as untrusted text. This is an instruction to the model: it is covered by prompt tests, not by a live search test.
