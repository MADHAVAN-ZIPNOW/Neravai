# Template Builder

Upload one petition (PDF or DOCX). The system removes every case-specific fact, keeps the standard legal wording,
and stores the result as a draft template in the same shape as the hand-made divorce template (v1.2). A lawyer reviews
it, saves it as a new template, a new variant or a new version, and approves it. The Petition Assistant then offers it
like any other template. It is a separate module: it does not use the ingestion pipeline, its queue or its tables.

Dashboard: **Template Builder** (sidebar, above Petition Assistant), `/template-builder`.

## How a build works

| Stage | What happens | Code (`backend/app/petition/builder/`) |
|---|---|---|
| extract | PDF or DOCX to paragraphs. PDF lines are joined back into paragraphs. Scanned pages use OCR; old Tamil fonts are converted. Headers, footers and text boxes are never read. | `extract.py` |
| segment | Court heading, parties, title, party details, numbered clauses, prayer, verification, documents, addresses, counsel page, separate filings. | `segment.py` |
| find_facts | Dates, amounts, case/FIR numbers, ages, phone and ID numbers, names, relations, addresses, places (English and Tamil). The same person, date or address is one variable everywhere. | `detect.py`, `names.py`, `facts.py`, `registry.py` |
| build_template | Standard clauses stay as fixed text; clauses that tell the story become one `{{grounds_section}}`; the documents table becomes `{{documents}}`; the court place becomes `{{court_city}}`. A mixed clause is split sentence by sentence. | `clauses.py`, `assemble.py` |
| verify | A sweep removes any leftover fact. Then checks: no original fact left, no date/amount/ID left, the template fills in with sample values, usual sections present, text read with normal spacing, plus the upload validator. | `verify.py`, `pipeline.py` |
| compare | The new template is compared with stored templates of the same kind. | `match.py` |

Variable names follow the divorce template (`petitioner_name`, `marriage_date`, `court_fee_amount`, ...). A fact with no
fixed name gets a numbered name (`person_name_1`, `event_date_1`). Nothing is invented: every word in a template comes
from the uploaded petition.

### The local model
`qwen2.5:7b` (already used by the assistant) is asked only about **doubtful sentences** ("standard wording or story?"),
after the facts are masked, with a fixed JSON answer. If the model is off, slow or wrong, the sentence is treated as story
(the safe side) and the report says so. Measured on this PC: about 2 s per answer once loaded, 160 s for a cold load.
Nothing else is left to the model.

### Safety rules
- No client text goes to any outside service. Logs hold ids, stages, counts and error types only.
- The database stores the masked template and a report with fact *types*, variable names and a one-letter preview, never the fact.
- The uploaded file is stored privately (`builds/<id>/source.<ext>`, path built from the id only) and **deleted when the build is saved or discarded**.
- The template's DOCX base is made from scratch, never copied from the upload.
- Only an admin can approve, either on a saved template or with **Publish** (save + approve in one step). Approval is audited. An identical upload is never stored.
- A failed check blocks saving. A text-reading problem (words run together) blocks the build instead of risking a leak.

## What the lawyer sees (kept simple)
- **Same as a stored template:** one message and one button, **Delete this upload**.
- **Not the same:** one button, **Publish for users** (admin: save + approve in one step; uploader: **Send for legal review**).
  Everything else (decision, label, description, type, language, Save draft) is under **Advanced options**.
- **Blocked by a check:** the reasons, plus Retry and Delete.

## Variants and versions
A **variant** is one `template_name`; its **versions** are numbered under it (`1.0`, `1.1`). On upload the builder suggests:

| Suggestion | When | Saved as |
|---|---|---|
| duplicate | standard wording identical to a stored template | blocked unless the lawyer explicitly picks variant/version |
| new version | 90% or more similar to a stored template | same name, next version |
| new variant | 45% to 90% similar | new name `<base>_<label>`, version 1.0 |
| new template | below 45% or nothing stored | `<state>_<type>_<language>`, version 1.0 |

The lawyer can change the decision, the variant label and description, the petition type, jurisdiction and language before saving.
The Petition Assistant's template picker shows each variant's label and description and a version selector
(`older_versions`). `GET /api/templates/catalog` lists every variant with all its versions.

## API
| Endpoint | Role | Notes |
|---|---|---|
| `POST /api/template-builds` | admin, uploader | multipart `file`; 202; the same file again returns the same build |
| `GET /api/template-builds`, `/{id}` | owner or admin | list, detail with report, draft sections and events |
| `PATCH /api/template-builds/{id}` | owner or admin | decision, variant label/description, type, jurisdiction, language |
| `POST /api/template-builds/{id}/publish` | admin | save as the suggested template/variant/version **and approve** in one step; 409 if identical to a stored template or blocked |
| `POST /api/template-builds/{id}/save` | owner or admin | `{status: draft or ready_for_legal_review}`; goes through `save_template` |
| `POST /api/template-builds/{id}/retry`, `DELETE /{id}` | owner or admin | retry a failed build; discard (deletes the stored file) |
| `GET /api/templates/catalog` | any signed-in user | variants and versions; filters `petition_type`, `jurisdiction`, `language` |
| `POST /api/templates/{id}/approve` | admin | draft or in-review to approved; sets `approved_by`; audit-logged |

Database: migration `0008` adds `template_builds`, `template_build_events` and, on `templates`, `variant_label`,
`variant_description`, `content_fingerprint`, `build_id`. Builds run one at a time in a background thread; a build with no
news for 30 minutes (server restart) is marked failed and can be retried.

## Tests
`python -m pytest tests -q` (inside the api container, see `CLAUDE.md`): `tests/petition/builder/` has 30 tests, including
made-up English and Tamil petitions built end to end (no original fact may survive), real DOCX and PDF files, the
hand-made divorce template as the reference for variable names, and the safety nets.
`tests/petition/builder/e2e_scratch_db.py` runs every endpoint against a throw-away database.

## Known limits (be honest with lawyers)
- **Tamil names and places the rules cannot see** (not next to a title, a relation word, a party line or an address cue, and
  not repeated from one that was) can stay in standard clauses. The lawyer must read the **Template** tab before approving.
  The status is always `draft` until a lawyer approves.
- PDFs whose text layer is broken (words run together) are refused with a clear message: upload the DOCX or a cleaner PDF.
- A clause that mixes legal wording and events inside one sentence is treated as story (safe side) and flagged.
- Children, dowry and other optional clauses are not made conditional from a single petition. Upload a petition that has
  them as a **variant**.
- The review screen cannot edit template text yet; changes are made by re-uploading a corrected petition.
- The documents table renderer still prints Tamil labels for original/copy, so English templates with a documents
  table need that label map made language-aware (small change in `template_renderer.py`).
- **Chat for any petition type.** For every template except the divorce one, the chat asks for whatever that template is
  still missing (up to 10 questions at a time) and reads the typed facts into the template's own fields: lines written as
  `Label: value` by rules, the rest by the local model, which is asked only for the missing fields. A text answer is kept only if
  its words appear in what the lawyer wrote, so nothing is invented. Measured on a made-up bail template with the real
  model: 11 of 11 fields correct (English and Tamil), 0 invented. Code: `services/template_fact_extractor.py`.
  Numbered variables are named from the words before them in the petition (for example `FIR No (Reference number 1)`);
  there is no screen yet to rename a field.
