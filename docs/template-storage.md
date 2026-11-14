# Template storage, selection and download (local only)

Template DOCX files are kept on the server's own disk. No S3, MinIO or other storage service is used, and no AI
model chooses a template. All files here mirror `Lawyer AI/backend/`.

## What was added

| Part | File |
|---|---|
| Migrations | `alembic/versions/0005_petition_templates.py` (tables), `0006_local_template_storage.py` (`file_url` becomes `file_path`) |
| Models | `app/db/template_models.py` |
| Schemas | `app/schemas/template_schema.py`, `app/schemas/template_select_schema.py` |
| Local file storage | `app/services/local_template_storage.py`, `app/core/template_settings.py` |
| Selection repository | `app/db/template_selection_repository.py` |
| Selection service | `app/services/template_selection_service.py`, `template_catalog.py` |
| Upload service | `app/services/template_service.py`, `template_validation.py`, `app/db/template_repository.py` |
| Classifier | `app/services/template_intake_classifier.py` |
| Endpoints | `app/api/templates.py`, `app/api/template_download.py`, `app/api/template_deps.py` |
| Tests | `tests/test_template_*.py` |

## Set-up

1. Copy the files into `backend/`. Create the new package `app/schemas/` (its `__init__.py` is included).
2. In `app/api/main.py` import `template_download` and `templates` from `app.api` and add them to the router loop.
3. Set `TEMPLATE_STORAGE_ROOT` (default `/var/legal_app/storage/templates`). The folder must be outside any
   served web folder and writable only by the app user. In Docker Compose, mount a private host folder, for
   example `F:\Lawyer Ai\data\templates:/var/legal_app/storage/templates`.
4. Run `alembic upgrade head` (applies 0005 and 0006). If 0005 was already applied with the old `file_url`
   column, 0006 renames it and clears any web address in it; those DOCX files must be uploaded again.
5. No new dependency is needed (`boto3` is not used).

## Storage rules

- The database stores only a relative path: `templates/<template_name>/v<version>/<template_name>_v<version>.docx`.
  The first part is the root folder's own name, so the path is relative to the root's parent. A database rule
  (`ck_templates_file_path_relative`) refuses a leading `/`, a drive letter, `..`, a backslash or a `://`.
- The folder and file name are built only from the template name and version, which are checked against
  `^[a-z][a-z0-9_]{2,119}$` and `^\d+\.\d+(\.\d+)?$`. A user-supplied file name or path is never used.
- `validate_template_path` accepts only that exact shape, then resolves the path (following symlinks) and
  requires it to stay inside the root.
- Folders are mode 0700 and files 0600.
- A file is written to a temp file, moved into place just before the database commit, and put back (or removed)
  if anything fails, so the database and the disk do not drift apart.
- Files are never served as static files. The only way to read one is the download endpoint.

## Endpoints

| Endpoint | Who | Notes |
|---|---|---|
| `POST /api/templates` | admin | multipart: `template_json`, `template_docx`, `allow_update`. 201, 409 duplicate or locked, 413, 422, 503 |
| `POST /api/templates/select` | any signed-in user | rule-based choice among **approved** templates |
| `POST /api/templates/classify` | any signed-in user | reads a request, reports type, state, language, ground and what is missing; it never picks a template |
| `GET /api/templates/{id}/download` | admin, uploader | approved templates only, except admins; 401 no login, 403 wrong role, 404, 503 |

Download responses use `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`, and the file name is
generated from the template name and version.

## Selection rules (`POST /api/templates/select`)

Input is `petition_type`, `jurisdiction`, `language` and an optional `legal_ground`. Input is normalised:
`Tamil Nadu` becomes `Tamil Nadu, India - Sub Court`, `tamil` becomes `Tamil`. Unknown jurisdictions and
languages return 422. Levels, in order; the first level with an approved template wins:

1. exact petition type, jurisdiction and language (`match_level: exact`)
2. same petition type and state, exact language (`state_fallback`)
3. same petition type and language (`language_fallback`)
4. same petition type only (`type_fallback`)

One approved match returns `template_selected`; several return `multiple_templates_found`, newest version
first. With no approved match, `template_not_approved` is returned if a draft or review template matches,
otherwise `template_not_found`. Drafts are never selected.

## Decisions to confirm

- **Latest version only.** Only the newest approved version of each `template_name` is offered, so a new version
  does not make every lawyer choose between 1.2 and 1.3. Set `LATEST_VERSION_ONLY = False` in
  `template_selection_service.py` to list all versions.
- **`legal_ground` is accepted but not used.** Templates have no ground column; the petition type already
  carries it (for example `divorce_contested_cruelty`).
- **Petition type is a code.** Uploads store `divorce_contested_cruelty`, not the long title. The v1.2 title maps
  to that code in `PETITION_TYPE_ALIASES` (`template_catalog.py`). Better: put the code in the template JSON.
- **`match_level` is an extra response field**, added so the screen can show a fallback.
- **Classifier.** The repo bars sending client text to outside services and has no local language model, so
  the classifier is deterministic rules following the intake prompt's schema. It never copies request text into
  its answer or logs, never returns a template ID, and ignores `existing_case_facts` (only the request counts).

## Gap: nothing can be approved yet

Selection uses only `status = 'approved'`, and an upload cannot be `approved`. No approval endpoint exists, so
until one is built (a lawyer action that sets `status` and `approved_by`), `/select` will answer
`template_not_approved` for every uploaded template.

## Tests

From `backend/`: `python -m pytest tests -q`. The 116 non-database tests cover all 16 cases asked for. The 12 tests
in `test_template_db_integration.py` need `TEST_DATABASE_URL` pointing at a scratch PostgreSQL database (they
create and drop the template tables) and are skipped otherwise. No SQL was run while writing this code.
