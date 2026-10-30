# Lawyer AI — CLAUDE.md (Project Context & Working Rules)

Applies only to this repo. (The `CLAUDE.md` in a parent folder belongs to WeCare4U — ignore it here.)

## 1. Scope
First module of a larger Lawyer AI platform: **reliable, automated, any-format document ingestion into pgvector + an operations dashboard.**
Do NOT build search, RAG, chat or LLM answering yet. Keep the schema and API ready for them.

Input: real client case files (PDF, DOCX, DOC, images, XLSX, ...), many in **Tamil**. Treat all of it as confidential.

## 2. Tech stack (fixed)
- Backend: Python FastAPI. Workers: Python.
- DB: PostgreSQL + pgvector (HNSW, cosine). Redis (locks, idempotency, embedding cache). RabbitMQ (stage queues, retries, DLQ). MinIO (originals + artifacts).
- Extraction: PyMuPDF native text; **Tesseract (`eng+tam`)** for scanned pages (not PaddleOCR: lighter image, good Tamil); headless LibreOffice for DOC/DOCX/ODT/PPTX → PDF.
- Cap OCR worker concurrency to available RAM; the case set has ~850 images plus scanned PDFs on CPU.
- Dashboard: React (read-only, talks only to backend APIs).
- Ops: Docker Compose, Prometheus + Grafana, structured JSON logs.

## 3. Decisions made by default (change only if the user says so)
- **Embeddings run locally** (multilingual model that supports Tamil). No client text goes to an external API unless the user explicitly approves a provider.
- Start with `multilingual-e5-base`; benchmark `bge-m3` (better Tamil, heavier) on the sample before the full run. Switching = re-embed via the model-version field.
- **Personal files are indexed** like everything else (e.g. `SIVAGURUNATHAN PERSONAL FILES/`). Keep an `INDEX_EXCLUDE_FOLDERS` setting (empty by default) so any folder can be skipped later.
- Dashboard is built **Render-ready** but runs locally first. A Render-hosted dashboard needs a publicly reachable API; do not expose the local DB/API without the user's go-ahead.
- Secrets only via `.env` / Docker secrets. Never hard-code or commit them.

## 4. Machine layout (Windows)
```
F:\Lawyer Ai\data\{incoming,processing,processed,failed,quarantine}   -> mounted at /data/*
F:\Lawyer Ai\storage\minio      MinIO files
F:\Lawyer Ai\backups            DB dumps
F:\Lawyer Ai\layersdata         raw source zip (COURT FILES, ~3,280 files)
F:\docker                       Docker Desktop disk image
```
- Case files stay OUTSIDE the repo. Path comes from `.env` (`DATA_DIR`), never hard-coded.
- Folder names under `incoming` (e.g. `BANUMATHI CASE/`) become `matter_name` metadata.
- Docker on this machine also runs another project (`elvarn-*`). Never touch its containers, images or volumes. Keep Docker storage small: no unneeded images/volumes.

## 5. Intake
Watch `/data/incoming` continuously (and accept uploads via dashboard → API → MinIO; same pipeline).
- Detect type by **content (magic bytes)**, not extension.
- SHA-256 every file; never process a duplicate hash.
- **Cross-format duplicates:** the same document often exists as `.pdf` and `.docx` (different hashes). After extraction, also hash the *normalised text*; if it matches an existing document, link it as an `alternate_format` of that document and do not embed it again.
- Corrupt / encrypted / unsafe / unsupported (`.exe`, `.lnk`, `.ini`, `.tmp`, `.psd`, fonts) → `/data/quarantine`. Never execute uploaded files.
- ZIP: unpack with zip-bomb limits (file count, total size, depth); each member is its own job.
- Success → `/data/processed`. Permanent failure → `/data/failed`. Never auto-delete originals.

| Format | Handling |
|---|---|
| PDF | native text, OCR per scanned page |
| DOCX/DOC/ODT/PPTX | LibreOffice → PDF, then normal path |
| JPG/PNG/TIFF | OCR, one page per image |
| XLSX/XLS/CSV | each sheet → structured table text |
| HTML/TXT | text directly |

Every format is normalised to the same **pages → blocks** model, so stages after normalisation are format-agnostic.

## 5b. Build phases (keep Docker small)
Phase 1 core only: Postgres+pgvector, Redis, RabbitMQ, MinIO, API, workers. Phase 2 dashboard. Phase 3 Prometheus + Grafana. Render deployment after the pipeline works locally.

## 5c. Approved v1 decisions (user-approved, treat as requirements)
1. Max chunk 500 tokens (embedding model reads 512); target 400–480; min 100; overlap ≤100.
2. One job queue in v1, but stage→queue mapping lives in config (`STAGE_QUEUES`) and the runner hands a job to another queue when the next stage maps elsewhere, so OCR and embedding can move to their own queues later with no pipeline rewrite.
3. No MinIO. Originals stay in `data/processed` (and `quarantine`/`failed`).
4. Old-version vectors are kept until the new version passes the mandatory acceptance checks; only then flip active version, delete old vectors, mark old ARCHIVED.
5. Manual OCR review actions per page: **Approve & Index**, **Reject**, **Re-OCR with higher DPI** (API + dashboard). Each re-runs the pipeline from the first affected stage (job resumes; pages are kept).
6. Script sanity check on every page (native or OCR): gibberish from legacy Tamil fonts (high Latin-extended ratio, vowel-less tokens, private-use chars) → try OCR fallback once; if still insane → `NEEDS_REVIEW` with `review_reason`, not indexed.
7. Scanned/native tables keep row/column order; uncertain tables (ragged column counts, low confidence) → `TABLE_NEEDS_REVIEW`, excluded from chunks until the page is approved.
8. Dashboard authentication is required; retry / delete / reprocess / review actions need the `admin` role (403 otherwise). API refuses to start with an empty or default dashboard password.
9. Status integrity: mandatory acceptance checks = page count, no missing pages, page→text mapping, no duplicate chunks/hashes, embedding count = chunk count, every chunk embedded, valid page metadata, no partial indexing, no old-version leakage, rollback validation. If any mandatory check fails → `FAILED` + rollback of the new version (old version stays active); never `COMPLETED*`. Warning-level checks (section detection, annexure separation, table extraction, OCR/table review flags) → `COMPLETED_WITH_WARNINGS`. `COMPLETED` only with zero warnings.
10. Rollback status (`NOT_NEEDED` | `ROLLED_BACK` | `ROLLBACK_FAILED`) and every version's status (ACTIVE / PROCESSING / SUPERSEDED / ARCHIVED / FAILED) are stored and shown on the dashboard.

## 6. Pipeline (exact order — do not remove or reorder stages)
1 New file detected → 2 File validation → **3 Format detection & normalisation** → 4 Duplicate check → 5 Document version check → 6 Job creation → 7 Page-by-page extraction → 8 OCR for scanned pages → 9 OCR quality validation → 10 Text cleaning → 11 Table & layout extraction → 12 Legal structure detection → 13 Paragraph grouping → 14 Chunk creation → 15 Chunk quality validation → 16 Embedding generation → 17 pgvector upsert → 18 Old-version cleanup → 19 Ingestion acceptance tests → 20 Job completion.

Each stage: own RabbitMQ queue, retry with exponential backoff, DLQ after max retries, writes a `job_events` row, idempotent, Redis lock per document.

## 7. Extraction / OCR / cleaning
- Page by page; never one blob. Native text first; OCR only the weak page. Store page number, `extraction_method` (`native_text`|`ocr`), `ocr_confidence`.
- OCR prep: high-res render, deskew, denoise, contrast, shadow removal, correct language.
- OCR confidence: `>=0.85` ACCEPT · `0.70–0.84` ACCEPT + review flag · `<0.70` retry / NEEDS_REVIEW. After failed retry: page = `OCR_FAILED`, to review queue, continue other pages, do not index unreadable text.
- Clean: repeated headers/footers (detected across pages, never blind first/last line), page numbers, printer marks, blank lines, broken hyphenation, OCR artifacts, invalid Unicode. Repair line breaks into paragraphs.
- Preserve: dates, case numbers, court/party/advocate names, paragraph numbers, headings, citations, annexure refs, tables.
- Tables → structured text keeping rows/columns/headers. Fix multi-column reading order. Stamps/signatures = non-content markers. Annexures stay separate logical sections. Store page + layout type per block.

## 8. Legal structure & chunking
- Detect: title page, index, parties, facts, grounds, prayer, annexures, affidavits, evidence, interim applications, headings, numbered paragraphs. Hierarchy: Document → Major section → Sub-section → Paragraph group → Chunk. Never mix unrelated sections.
- Split by structure first; split oversized blocks by tokens only. Target 400–600 tokens, max 800, min 100, overlap 75–100 on sentence boundaries.
- Never cut inside dates, case numbers, citations, party names, section numbers. New major section on a new page → new chunk.
- Chunk metadata: start_page, end_page, section_title, paragraph_numbers, SHA-256 content hash.

## 9. Embeddings & versioning
- Embed only validated chunks; batch; cache by content hash (Redis); backoff on timeouts; store model name/version/dimension; no duplicate embeddings.
- Logical key = matter folder + file stem + file type. Same logical key + new SHA-256 = new version. A `.docx` and a `.pdf` with the same stem are NOT versions of each other (see cross-format duplicates). Old = SUPERSEDED. Index new fully → pass acceptance tests → only then delete old vectors → old = ARCHIVED. Keep original PDF for audit. On indexing failure roll back partial chunks; previous active version stays intact.
- Upsert key: `document_version_id + chunk_index + embedding_model_version`.

## 10. Database
Tables: users, documents, document_versions, document_pages, document_blocks, document_chunks, ingestion_jobs, job_events, processing_errors, ingestion_test_results. Migrations via Alembic.
`document_chunks`: id, document_id, document_version_id, chunk_index, start_page, end_page, section_title, paragraph_numbers, content, token_count, content_hash, embedding_model, embedding_model_version, embedding, created_at. HNSW index, cosine.

Job statuses: DETECTED, VALIDATING, QUEUED, EXTRACTING, OCR_RUNNING, OCR_REVIEW, CLEANING, LAYOUT_PROCESSING, STRUCTURING, CHUNKING, EMBEDDING, INDEXING, ACCEPTANCE_TESTING, COMPLETED, COMPLETED_WITH_WARNINGS, FAILED, DEAD_LETTER, SUPERSEDED, ARCHIVED.
Version statuses: ACTIVE, PROCESSING, SUPERSEDED, ARCHIVED, FAILED.

## 11. Acceptance tests (before COMPLETED)
Page count correct · page→text mapping · no missing pages · no duplicate chunks/hashes · sections & annexures separated · tables extracted · embedding count = chunk count · every chunk has an embedding and valid pages · no partial indexing · no old-version vector leakage · rollback works. Results go to `ingestion_test_results`.

## 12. API (FastAPI, basic auth, role-ready)
`GET /api/documents` · `/{id}` · `/{id}/pages` · `/{id}/chunks` · `/{id}/jobs` · `GET /api/jobs` · `/{id}` · `POST /api/jobs/{id}/retry` · `POST /api/documents/{id}/reprocess` · `DELETE /api/documents/{id}` · `GET /api/metrics/{overview,queue,ocr,database}` · `GET /api/health` · live events via SSE (`/api/events`). Log every retry, delete, reprocess, approval.

## 13. Dashboard (React, read-only, live)
Pages: Overview · Documents (view/retry/reprocess/delete) · Pipeline View (stage, history, duration, errors) · OCR Quality (per-page confidence, low/failed, review queue) · Errors & Retries · Database Health · Queue Health · Upload. Updates live from `job_events` via SSE. Never processes files itself.

## 14. Coding standards
- Python: PEP8, type hints, thin routers, DB access in repositories, business logic in services, small functions. TypeScript strict, functional components, named exports, no `any`, no `console.log` in production.
- Files kebab-case (TS) / snake_case (Python); keep files ~250 lines or less; minimal comments, only for non-obvious decisions.
- Layout: `backend/app/{api,services,workers,models,schemas,db,core}`, `dashboard/src`, `infra/`, `docs/`, `tests/`.
- No silent failures; every failure produces a job event + processing_errors row.

## 15. Working rules for Claude
- Git: stay on `feature/*` branches; commit only when asked; never push or merge without being told. Never commit `.env`, data, or secrets.
- Confirm before: deleting data, `docker prune`, pulling large images, extracting the 1.2 GB zip, sending data to any external service.
- Test on a 20–30 file sample from the case set before running all files.
- Verify against the running system (curl the API, query the DB) before claiming a stage works.
