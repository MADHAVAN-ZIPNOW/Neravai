# Petition Assistant: architecture review

Written for the team and architects. Every statement below was checked against the code in `backend/app/petition/` on 2026-11-12, unless marked "not verified". Nothing was run: the database, containers and Ollama were not inspected.

## 1. What it is

A chat assistant that collects the facts of a divorce case from a lawyer and fills an approved legal template to produce a DOCX (and PDF) draft. It does not write the petition. Every word in the output comes from the template or from the lawyer's own text.

## 2. The model

| Item | Value | Source |
|---|---|---|
| Model | `qwen2.5:7b` (default and Compose setting) | `core/ai_settings.py`, `docker-compose.yml` |
| Runtime | Ollama on the host PC, reached at `http://host.docker.internal:11434` | `docker-compose.yml` |
| Call | `POST /api/chat`, `stream: false`, `format: json` | `ollama_client.py` |
| Settings | temperature 0, context 3072 tokens, max answer 450 tokens, keep-alive 30 min, timeout 300 s | `ai_settings.py` |
| Job | **One job only:** read free text into a fixed JSON shape of case facts | `ollama_prompt.py` |
| Output check | Pydantic `ExtractedFacts`; on failure one retry that includes the validation error; then `OllamaBadResponse` | `ollama_client.py` |
| Hardware | CPU only (no GPU) | project notes |

The model is **not** used for: template choice, replies to the lawyer, wording, layout, dates, or grounds. Those are rules.

The prompt tells the model to copy only stated facts, keep names in the original script (Tamil stays Tamil), return compact JSON with only the keys it found, and use `YYYY-MM-DD` dates.

## 3. Components

```
Browser (React, /assistant)
   │  /api/*  (Vite proxy; optional public ngrok tunnel)
   ▼
FastAPI (api container)
   ├── routers   chats.py, cases.py, templates.py, template_download.py     (thin, role check)
   ├── services  chat, case, facts, quick_facts, selector, renderer, layout, docx, pdf
   ├── db        repositories + SQLAlchemy models
   ├── PostgreSQL     templates, chats, cases, generated_documents
   ├── Ollama (host)  qwen2.5:7b  (facts extraction only)
   ├── Volume legal_app_storage   template DOCX + generated DOCX/PDF (relative paths only)
   └── LibreOffice (in api image)  DOCX -> PDF
```

Libraries: FastAPI, SQLAlchemy 2.0, Alembic, Pydantic, python-docx 1.2.0 (`requirements-extra.txt`), LibreOffice, PyMuPDF (PDF check).

Access control: every route uses `require_upload` (admin or uploader role). Every case, chat and document is looked up by the signed-in user's name; another user's id returns "not found".

## 4. Flow 1: one chat message (`chat_service.send_message`)

1. **Save first.** The user message is committed in its own transaction, so it is kept even if the model fails.
2. **Rules** (`quick_facts.quick_parse`). A message is "simple" if every line is `label: value` with a known Tamil or English label, a known form field, or one short request line (70 characters or fewer, no digits, no personal markers). Results are instant and use no model.
3. **Model**, only if the rules return nothing: `OllamaClient.extract_case_facts(text, known_facts)`. Known facts are compacted to save tokens.
4. **Merge** (`case_facts.merge_facts`). New facts are added; a blank never erases a known value; children are matched by name or date of birth; grounds and reliefs are de-duplicated; incident text is appended.
5. **Template selection**, if the case has none (`case_template_selector.run_selection`, rules only). Petition type must be classified with confidence of 0.90 or more. Lookup order: exact (state and language), same state and language, same language, same petition type. One usable template of the kind is used without asking and flagged as assumed.
6. **Form lines.** Labelled form details are coerced to the template's field types; unreadable ones are reported back, not guessed.
7. **Reply** (`assistant_replies.build_reply`), built by rules in the language the lawyer typed: known details, numbered missing list, or "ready to generate".
8. Facts, template choice and reply are saved in one transaction with a row lock on the case.

If the model fails, the user message stays saved but no assistant message is written.

## 5. Flow 2: generate (`case_service.generate_document`)

One database transaction with a row lock on the case:

1. Load the template definition; refuse if none, or if its status is not usable.
2. `template_renderer.render`:
   - `missing_keys` against required fields (plus dependent fields, e.g. children when `has_children`). Raises `MissingRequiredFields`.
   - `validate_dates`: marriage in the past, separation after marriage and not after signing, signing today or later, each child born after marriage and not in the future. Raises `InvalidCaseData`.
   - Section rules include or exclude sections. `jurisdiction_petitioner_left` and `jurisdiction_both_left` are always excluded because their Tamil wording is not approved.
   - Fill `{{placeholders}}`, the children clause, and the documents table. A document type without an approved Tamil label (certified copy) is refused.
   - Grounds: the lawyer's own incident text, numbered from 2 (paragraph 1 is the marriage), not rewritten.
   - Any `{{...}}` left over raises `UnresolvedPlaceholders`.
3. `petition_layout` styles each section; `docx_builder` writes it onto the template's own DOCX with python-docx.
4. `GeneratedStorage.write` saves the file; a `generated_documents` row links it. If the database step fails, the file is deleted.
5. Response: `document_id`, `status: draft`, `pending_sections`, `download_url`.

## 6. Flow 3: download

`GET /api/generated-documents/{id}/download?format=docx|pdf`. Owner only (else 404). DOCX is sent as stored. PDF is made by LibreOffice on first request, saved, and reused; the result must be a non-empty A4 PDF (503 otherwise). Responses carry `no-store` and `nosniff`.

## 7. Data model

| Table | Holds |
|---|---|
| `templates` | name, petition type, jurisdiction, language, version, status (`draft`, `ready_for_legal_review`, `approved`), file path, raw JSON, `approved_by`. Constraint: status is `approved` exactly when `approved_by` is set. |
| `template_sections`, `template_fields`, `template_conditions` | sections, field definitions, include/exclude rules |
| `ai_section_rules` | drafting rules for AI sections (`must_not_include`, `requires_lawyer_approval`) |
| `template_audit_logs` | create/update history |
| `cases` | owner, template, petition type, jurisdiction, language, status, `case_data` JSONB (`facts` from chat, `fields` from manual edits) |
| `chat_sessions`, `chat_messages` | one chat per case, messages with role |
| `generated_documents` | case, template and version, status (`draft`, `reviewed`, `approved`), relative file path |

Migrations 0005, 0006 and 0007. File paths are enforced relative by a database check (no `..`, drive letter, backslash or URL).

Effective values for rendering are the extracted facts with the lawyer's manual edits on top (`effective_fields`).

## 8. Output format (`docx_builder.py`)

A4; margins left 3.0, right 2.0, top 2.5, bottom 2.0 cm; 14 pt TAU-Marutham for Tamil; line spacing 1.25 (1.15 inside table cells); page number in the footer; documents table columns 12/20/50/18 percent. PDF uses Noto Serif Tamil because TAU-Marutham is not installed on the server.

## 9. Findings and risks

1. **No template approval path.** `APP_ENV` defaults to `production`, where only `approved` templates are usable, and the schema requires `approved_by` for that status. No API endpoint approves a template. So in production the assistant has nothing to use until one is added.
2. **Pending grounds text can reach the DOCX.** If no grounds or incidents are given, the renderer writes `[GROUNDS_SECTION_PENDING]` (square brackets, so the leftover-placeholder check does not catch it) and lists it in `pending_sections`. The file is still generated and marked `draft`. The screen must make the pending list impossible to miss.
3. **Document status never advances.** The schema allows `reviewed` and `approved`; the code only ever creates `draft`, and no endpoint changes it.
4. **Model call blocks the request.** The call is synchronous with a 300 s timeout; on CPU, a long paragraph takes about 100 s (project notes). Whether this ties up a worker thread depends on how the route is declared (not verified).
5. **Model availability and memory.** On this PC the model load can fail with low RAM (project notes). The screen blocks sending when the model is not ready, even for labelled lines the backend could read without it (from the older architecture doc; not verified in the frontend).
6. **Single model, no fallback.** A smaller model needs approval because the spec names `qwen2.5:7b`.
7. **Public tunnel.** Compose runs ngrok to the dashboard. Use made-up data until a proper login exists.
8. **Narrow coverage.** One template (`tn_divorce_contested_13_1_ia_tamil`, v1.2, status `draft`). Not built: English and 13B templates, other courts, affidavit, synopsis, list of dates, wording for several children, certified copies, and the "petitioner left" and "both left" cases.
9. **Privacy handling is good.** Logs carry ids, codes and counts only; model prompts and replies are never logged; paths are relative; ownership is checked on every call.
10. **Rules over model is the right split.** The model can only return a fixed JSON shape, validated and retried once; it cannot choose a template or write legal text.

## 10. Differences from `petition-assistant-architecture.md`

- That doc lists the template choice order as exact, state, language, type. The code has the same four levels (`LEVELS` in `template_selection_service.py`), but the selector first needs a petition type at 0.90 confidence and falls back to "the only template of this kind" when state or language is missing.
- That doc does not give line spacing; the code has 1.25 (1.15 in table cells). Earlier project notes said 1.5 and 12 pt; the code now has 1.25 and 14 pt.
- Margins and font size match the doc. The 1.27 cm indent was not checked.

## 11. Not verified

Frontend code, `petition_layout.py` details, `template_intake_classifier.py` rules, `assistant_replies.py` wording, whether routes are `def` or `async def`, the test results, and the live system.
