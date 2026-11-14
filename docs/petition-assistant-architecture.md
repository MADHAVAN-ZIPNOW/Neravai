# Petition Assistant: how it works, from question to downloaded petition

Written for the team. Plain words. It covers only the Petition Assistant (divorce petition drafting), not the ingestion pipeline.

## 1. The big picture

```
 Lawyer's browser                         This PC (everything runs here)
 ┌────────────────┐   ngrok (optional)  ┌─────────────────────────────────────────────────────┐
 │ React page     │ ──────────────────► │ dashboard container (Vite, port 5173)               │
 │ /assistant     │                     │        │  /api/*  is passed on to                   │
 └────────────────┘                     │        ▼                                            │
                                        │ api container (FastAPI, port 8000)                  │
                                        │   ├─► PostgreSQL   chats, cases, templates, files   │
                                        │   ├─► Ollama (host PC, port 11434)  qwen2.5:7b      │
                                        │   ├─► private storage volume  templates + DOCX/PDF │
                                        │   └─► LibreOffice (inside the api container) → PDF  │
                                        └─────────────────────────────────────────────────────┘
```

- Nothing is sent to a cloud service. The model, the files and the database are all on this PC.
- The model is used only to read free text. Replies, template choice, wording and layout are decided by rules.
- If the PC, Docker or Ollama is off, the assistant stops (see section 9).

## 2. The journey of one message

The lawyer types or pastes text and presses Send.

| Step | What happens | Where |
|---|---|---|
| 1 | The screen sends `POST /api/chats/{id}/messages` with the sign-in (admin or uploader role). | `frontend/src/modules/assistant/hooks/use-chat.ts`, `services/assistant-api.ts` |
| 2 | The router checks the user and passes the text on. It holds no logic. | `app/petition/api/chats.py`, `assistant_deps.py` |
| 3 | The message is **saved first**, so it is never lost if the model fails. | `chat_service.send_message` |
| 4 | **Rules read it first.** Lines like `மனுதாரர் பெயர்: மீனா` become facts at once (under 1 second, no model). Blank lines are ignored. | `quick_facts.py`, `quick_form_fields.py` |
| 5 | If it is free text, the **local model** reads it. It must answer as JSON, which is checked and retried once. Names stay in Tamil. | `ollama_client.py`, `ollama_prompt.py`, `schemas/case_facts_schema.py` |
| 6 | New facts are **merged** into the case. A missing value never erases a known one. | `case_facts.py` |
| 7 | If no template is chosen yet, the **rules pick one**: exact match, then same state, then same language, then same petition type. One template of the right kind is used without asking. | `case_template_selector.py`, `template_selection_service.py`, `template_intake_classifier.py` |
| 8 | The assistant's **reply is built by rules**: what is known, a numbered list of what is missing, and "All required details collected. Generate petition?" when nothing is missing. | `assistant_replies.py`, `case_view.py`, `field_labels.py` |
| 9 | The reply and the updated case go back to the screen. The right panel shows the case, the missing list and the selected template. | `schemas/chat_schema.py`, `components/case-panel.tsx` |

Facts can also be typed in the **Edit case details** box: `PATCH /api/cases/{id}` (`app/petition/api/cases.py`).

## 3. Generating the petition

The lawyer presses Generate: `POST /api/cases/{id}/generate`.

```
case facts ──► validate ──► render text ──► style by section ──► build DOCX ──► store ──► download link
```

1. **Validate** (`case_facts.py`): every required detail is present and every date is real. If not, it stops and lists what is missing.
2. **Render** (`template_renderer.py`): applies the template's rules (which sections to include or leave out), fills the `{{placeholders}}`, builds the children sentence, the documents table and the grounds. Grounds are the lawyer's own text, or the incidents typed as numbered paragraphs. Sentences without approved Tamil wording (petitioner left, both left) are left out. A certified copy is refused. No placeholder may remain.
3. **Style** (`petition_layout.py`): decides how each section looks, copied from real petitions: bold centred court heading, party lines with the role at the right edge, bold and underlined headings, 1.27 cm indent, signatures on the right.
4. **Build the DOCX** (`docx_builder.py`): python-docx on the template's own DOCX file. A4, margins 3 / 2 / 2.5 / 2 cm, 14 pt TAU-Marutham, page numbers in the footer, signatures kept with their text, table kept with its signature.
5. **Store** (`generated_storage.py`): a private file under the storage volume, saved by relative path only. A row in `generated_documents` links it to the case.
6. The reply gives the screen a download address.

## 4. Downloading

`GET /api/generated-documents/{id}/download?format=docx|pdf` (`cases.py`)

- Only the owner can download. Another user's id answers 404.
- **DOCX:** sent as stored.
- **PDF:** made on the first request by LibreOffice (`pdf_export.py`), kept, and reused. Tamil is drawn with Noto Serif Tamil because TAU-Marutham is not installed on the server. The result is checked: it must be a valid A4 PDF.

## 5. Where templates come from

- A template is a JSON definition (fields, sections, rules) plus its DOCX file. The Tamil contested-divorce template is `tn_divorce_contested_13_1_ia_tamil`, version 1.2.
- `api/templates.py` handles upload, selection and classifying. The files are kept by `local_template_storage.py` (private, relative paths, atomic writes).
- Status controls use: `draft` works only when `APP_ENV` is `development` or `test`. In production only `approved` templates are used. **No approval endpoint exists yet.**

## 6. Database (PostgreSQL, Alembic 0005 to 0007)

| Group | Holds |
|---|---|
| Template tables (0005, 0006) | template definitions, fields, sections, rules, DOCX file paths |
| `chat_sessions`, `chat_messages` | one row per chat, one per message |
| `cases` | the extracted facts (JSON), the chosen template, language |
| `generated_documents` | one row per generated file, with the relative paths of its DOCX and PDF |

Database access is only in repositories (`app/db/*_repository.py`). Routers never touch it directly.

## 7. Screen structure (`frontend/src/modules/assistant/`)

```
pages/assistant-page.tsx        the page: chats list | conversation | case panel
components/                     message-pane (scrolling chat), message-input, case-panel,
                                top-bar (Generate, Download DOCX, Download PDF), edit-case-dialog,
                                template-picker, model-status-badge, chat-sidebar, debug-modal
hooks/                          use-chat, use-chat-sessions, use-model-status
services/assistant-api.ts       all calls to the backend
```

## 8. Safety and privacy

- Sign-in with the admin or uploader role is needed. Each user sees only their own chats, cases and documents.
- Logs hold ids and counts only: never message text, facts or document content.
- Nothing is invented: only the lawyer's facts and the template's wording go in. Missing details stop generation.
- The model never writes grounds in this version.
- **The ngrok tunnel is public.** Use made-up data until the app has a proper login.

## 9. What must be running

| Needed | If it is off |
|---|---|
| This PC, awake, with internet (for ngrok) | the link stops |
| Docker Desktop and the Lawyer AI containers | the page or API fails |
| Ollama with `qwen2.5:7b` | the page opens and the badge shows "not available". The screen blocks sending (even labelled lines) until the model is ready, although the backend itself reads labelled lines without the model |
| Enough free RAM | the model may fail to load ("insufficient system resources") |

The model runs on the CPU at about 4 tokens per second. Short text takes about 25 seconds, a long paragraph about 100 seconds.

## 10. Where to change what

| To change | Edit |
|---|---|
| Petition wording, sections, rules | the template JSON (then reload it) |
| How a section looks | `petition_layout.py`, `docx_builder.py` |
| Labels, field order, chat questions | `field_labels.py`, `quick_form_fields.py`, `quick_facts.py` |
| What the model is asked | `ollama_prompt.py`, `core/ai_settings.py` |
| PDF font or conversion | `pdf_export.py` |
| Template choice rules | `case_template_selector.py`, `template_selection_service.py` |

## 11. Not built yet

- English and mutual-consent (13B) templates, other courts and petition types.
- Template approval endpoint (needed before production use).
- Affidavit, synopsis and list of dates.
- Status labels and a validation report on the generated document.
- Tamil wording for several children, a certified copy, and the "petitioner left" or "both left" cases.
- A server deployment: it runs only on this PC.

## 12. Folder layout

The petition code lives apart from ingestion. Ingestion stays in the shared `app/api`, `app/db`, `app/services` and `app/workers` folders.

```
backend/app/petition/          everything for the Petition Assistant
  api/        chats, cases, templates, template download, dependencies
  services/   chat, case, rendering, layout, DOCX, PDF, Ollama, template selection
  db/         case, chat and template models and repositories
  schemas/    request and response shapes
  core/       model settings, template storage settings
backend/tests/petition/        its tests and the template fixture
backend/alembic/versions/      0005 to 0007 (migrations stay in one shared timeline)
frontend/src/modules/assistant/   its screens
```

The two groups share the API app (`app/api/main.py` includes both), the PostgreSQL database and the login.
