# API contract (dashboard <-> backend)

Base URL: `http://localhost:8000`. Auth: HTTP Basic (`DASHBOARD_USER` / `DASHBOARD_PASSWORD`) on every `/api/*` route except `/api/health`.
Pagination: `?limit=50&offset=0`, list responses are `{ "items": [...], "total": N }`. Timestamps are ISO 8601 UTC strings.

## Pipeline stage names (ordered) — `GET /api/pipeline/stages` returns this array
`DETECTED, VALIDATING, NORMALIZING, DUPLICATE_CHECK, VERSION_CHECK, JOB_CREATED, EXTRACTING, OCR_RUNNING, OCR_QUALITY, CLEANING, LAYOUT_PROCESSING, STRUCTURING, PARAGRAPH_GROUPING, CHUNKING, CHUNK_QUALITY, EMBEDDING, INDEXING, VERSION_CLEANUP, ACCEPTANCE_TESTING, COMPLETED`

Job `status` values: DETECTED, VALIDATING, QUEUED, EXTRACTING, OCR_RUNNING, OCR_REVIEW, CLEANING, LAYOUT_PROCESSING, STRUCTURING, CHUNKING, EMBEDDING, INDEXING, ACCEPTANCE_TESTING, COMPLETED, COMPLETED_WITH_WARNINGS, FAILED, DEAD_LETTER, SUPERSEDED, ARCHIVED.
Version `version_status`: ACTIVE, PROCESSING, SUPERSEDED, ARCHIVED, FAILED.

## Endpoints
- `GET /api/health` (no auth) -> `{status, postgres, redis, rabbitmq}` each `"ok"|"down"`
- `GET /api/documents?status=&q=` -> items: `{id, version_id, file_name, matter_name, file_type, version_number, version_status, job_id, job_status, current_stage, page_count, chunk_count, embedding_count, created_at, completed_at}`
- `GET /api/documents/{id}` -> document + `versions: [...]` + `latest_job`
- `GET /api/documents/{id}/pages` -> `[{page_number, extraction_method("native_text"|"ocr"), ocr_confidence|null, ocr_status|null, layout_type, text_preview}]`
- `GET /api/documents/{id}/chunks` -> items: `{id, document_id, document_version_id, chunk_index, start_page, end_page, section_title, paragraph_numbers: string[], token_count, content_hash, embedding_model, embedding_model_version, has_embedding: boolean, embedding_dims: number|null, created_at, metadata, content}`. `metadata` is the self-describing payload stored on every chunk row: `{document_id, file_name, file_type, matter_name|null, folder_path, version_number, file_hash, page_count, ingested_at, chunk_index, start_page, end_page, section_title|null, paragraph_numbers: string[], token_count, content_hash}`. The chunk Details window must show a "File" group (File name, Matter, File type, Folder, Version, File hash with copy, Pages in file, Ingested at) from `metadata`, next to the existing chunk fields. Each chunk card must have an expandable "Details" section listing every field except `content` (labels: Chunk id, Document id, Version id, Chunk number, Pages, Section, Paragraph numbers, Tokens, Content hash, Embedding model, Model version, Vector stored yes/no and dimensions, Created).
- `GET /api/documents/{id}/jobs` -> items (see jobs)
- `GET /api/jobs?status=` -> items: `{id, document_version_id, file_name, status, current_stage, retry_count, error_message, created_at, updated_at, completed_at}`
- `GET /api/jobs/{id}` -> job + `events: [{stage, status, message, duration_ms, created_at}]` + `errors: [{stage, page_number, error_type, message, retry_count, created_at}]`
- `POST /api/jobs/{id}/retry` | `POST /api/documents/{id}/reprocess` | `DELETE /api/documents/{id}` -> `{ok: true}`
- `POST /api/upload` (multipart `files`) -> `{accepted: [file names]}`
- `GET /api/metrics/overview` -> `{files_received, in_vector_db, partly_in_vector_db, needs_review, in_progress, failed_or_skipped, pages_total, pages_held, chunks_total, vectors_total, chunks_without_vector, queue_depth, dead_letter}`. The five file boxes never overlap: `files_received = in_vector_db + partly_in_vector_db + needs_review + in_progress + failed_or_skipped`. `in_vector_db` = finished, has chunks, no page held back. `partly_in_vector_db` = finished, has chunks, some pages held for review. `needs_review` = finished but zero chunks (nothing searchable). `in_progress` = unfinished documents plus files still waiting to start. `failed_or_skipped` = failed documents, files rejected at validation, duplicates. `pages_held` = pages in NEEDS_REVIEW / OCR_FAILED / TABLE_NEEDS_REVIEW (latest versions).
- `GET /api/metrics/queue` -> `{queues: [{name, messages_ready, messages_unacked}], dead_letter, workers: [{name, status, last_seen}]}`
- `GET /api/metrics/ocr` -> `{pages_ocr, avg_confidence, low_confidence: [page], failed: [page], needs_review: [page]}` where page = `{document_id, file_name, page_number, ocr_confidence, ocr_status}`
- `GET /api/metrics/database` -> `{chunks, vectors, index: {name, valid, size_bytes}, embedding_model, embedding_model_version, db_size_bytes}`
- `GET /api/events` (Server-Sent Events, auth via Basic) -> `data: {"type":"job_event","job_id":1,"file_name":"x.pdf","stage":"CHUNKING","status":"CHUNKING","message":"...","created_at":"..."}`

The dashboard is read-only except retry / reprocess / delete / upload / review actions.

## Additions (approved v1 changes)
- **Roles:** write actions (retry, reprocess, delete, upload, review actions) need role `admin`; others get `403 {"detail": "..."}`. `GET /api/me` -> `{username, role}`. The dashboard must hide/disable write buttons when `role != "admin"` and must not show them before login.
- **Jobs** (list + detail) gain: `rollback_status` (`"NOT_NEEDED"|"ROLLED_BACK"|"ROLLBACK_FAILED"`) and `warnings: string[]`.
- **`GET /api/documents/{id}`** `versions[]`: `{id, version_number, version_status, is_active, file_name, page_count, chunk_count, created_at, indexed_at, archived_at, alternate_of_version_id|null}`. Show old vs new version status and rollback status clearly (a Versions panel on Document detail and a rollback badge on job rows / pipeline view).
- **Pages** (`/api/documents/{id}/pages`) gain `review_reason|null`, `table_status` (`"OK"|"TABLE_NEEDS_REVIEW"|null`), `ocr_dpi|null`. `ocr_status` values: `ACCEPTED, REVIEW, NEEDS_REVIEW, OCR_FAILED, APPROVED, REJECTED`.
- **Review actions** (admin): `POST /api/documents/{id}/pages/{page_number}/approve` | `.../reject` | `.../reocr` with JSON body `{"dpi": 400}` (allowed 400 or 600) -> `{ok: true, job_id}`. The OCR Quality page is the review queue: needs-review list shows page, confidence, `review_reason`, table status, and the three buttons (confirm dialog). Approve & Index includes the page in chunks; Reject excludes it; Re-OCR re-runs OCR at higher DPI. Each starts a new job (the UI should follow it live).
- `GET /api/metrics/ocr` page items gain `review_reason`, `table_status`; `needs_review` includes both NEEDS_REVIEW pages and TABLE_NEEDS_REVIEW pages.
- **`GET /api/documents/{id}/validation`** (read-only, any role) — all validation results for the document's latest version, produced by the ingestion workers. The Document Detail page must show every block below in a "Validation results" panel with a clear pass / needs-review / fail badge each, and a one-line explanation:
  ```
  { version_id, job_id, job_status,
    file_validation:      { status: "valid"|"quarantine"|"failed", file_type, detail|null },
    duplicate_check:      { status: "passed"|"duplicate-of"|"pending", duplicate_of: {document_id, file_name}|null, detail|null },
    page_mapping:         { expected, processed, missing: number[], status: "ok"|"mismatch" },
    ocr:                  { native_pages, ocr_pages, method: "native_text"|"ocr", avg_confidence|null,
                            status_counts: {ACCEPTED?,REVIEW?,NEEDS_REVIEW?,OCR_FAILED?,APPROVED?,REJECTED?,PENDING?}, status: "ok"|"needs_review" },
    tamil_sanity:         { status: "passed"|"needs_review", pages: [{page_number, reason}] },
    section_detection:    { headings, annexures, sections: [{kind, title, blocks}] },
    table_validation:     { tables, status: "none"|"ok"|"needs_review", needs_review_pages: number[] },
    chunk_validation:     { chunks, min_tokens, max_tokens, avg_tokens, token_limit, over_limit, short, duplicates, embedded, status: "ok"|"problem" },
    embedding_validation: { expected, stored, status: "ok"|"mismatch" },
    pgvector_insert:      { inserted, index_valid, status: "success"|"failed"|"no_chunks"|"pending" },
    acceptance:           { status: "passed"|"warnings"|"failed"|"pending", tests: [{name, passed, details}] },
    rollback:             { status: "NOT_NEEDED"|"ROLLED_BACK"|"ROLLBACK_FAILED", active_version_id|null, active_version_number|null, summary } }
  ```
  Display only; there are no actions on this panel. Section order on screen: file, duplicate, page mapping, OCR, Tamil sanity, sections, tables, chunks, embeddings, pgvector, acceptance, rollback/version status.
- Job `status` can end as: `COMPLETED` (zero warnings), `COMPLETED_WITH_WARNINGS` (only warning-level issues), `FAILED` (mandatory check failed, rolled back), `DEAD_LETTER`.

## Search (backend only; the chat UI calls these) — details in `docs/search.md`
All are `POST` with a JSON body `{ query: string (1-1000), top_k: 1-100 (default 10), filters?: { court?, case_number?, document_type?, language?: "tamil"|"english"|"mixed", folder?, date?, date_from?, date_to?, document_ids?: number[], version?: number } }` and return `{ method, query, top_k, count, took_ms, results: Hit[] }`. Filters are applied inside the SQL query of every method.
Every `Hit` has `{ chunk_id, document_id, document_version_id, content, metadata, start_page, end_page, section_title, paragraph_numbers }` plus:
- `POST /api/search/dense` -> `score` (cosine similarity)
- `POST /api/search/sparse` (extra field `mode`: `any`|`all`|`phrase`|`websearch`, default `any`) -> `score` (full-text rank, higher is better, not capped at 1)
- `POST /api/search/hybrid` (extra fields `mode`, `candidates` 1-200) -> `dense_rank`, `dense_score`, `bm25_rank`, `bm25_score` (null when that search did not return the chunk), `rrf_score` (RRF, k = 60)
- `POST /api/search/colbert` (needs `SEARCH_COLBERT_ENABLED=true` and `python -m app.search.colbert_index`) -> `score` (MaxSim sum), `score_per_token`
- `POST /api/search/multivector` (needs `SEARCH_MULTIVECTOR_ENABLED=true` and `python -m app.search.multivector_index`; extra field `kinds`: any of `chunk`,`section`,`page`,`table`) -> `score`, `matched_kind`, `kind_scores`
- `GET /api/search/methods` -> `{ dense, sparse, hybrid: {enabled}, colbert: {enabled, indexed_chunks, model, dim}, multivector: {enabled, kinds, indexed_vectors: {kind: count}} }`
Errors: `404` method not enabled, `409` enabled but not indexed or wrong vector size, `422` invalid request, `401` no login.

## RAG operations (admin only; 404 while `RAG_ENDPOINT_ENABLED` is off) — details in `docs/rag-caching-observability.md`
- `GET /api/v1/rag/metrics` -> the A3 summary (unchanged) plus `enabled`, `by_cache` and `metrics` (every metric family with bounded labels).
- `GET /api/v1/rag/metrics/prometheus` -> the same families as Prometheus text.
- `GET /api/v1/rag/cache` -> `{enabled, caches: {query|answer: {enabled, entries, max_entries, ttl_seconds, evictions, expirations}}}`.
- `POST /api/v1/rag/cache/invalidate` body `{cache: "all"|"query"|"answer", document_ids: int[], version_ids: int[]}` -> `{enabled, invalidated: {cache: count}}`.
- `GET /api/v1/rag/traces?limit=50` -> `{traces: [{trace_id, request_id, status, duration_ms, answer_status, cache, slowest_stage, slowest_stage_ms, spans, rejected_attributes}]}`, newest first.
- `GET /api/v1/rag/traces/{trace_id}` -> `{trace_id, request_id, status, duration_ms, rejected_attributes, spans: [{name, span_id, parent_id, start_ms, duration_ms, status, error_type, attributes}]}`; 404 when no longer in memory.
