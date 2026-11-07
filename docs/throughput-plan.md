# Ingestion throughput plan

Goal: more documents/minute without changing retrieval quality, the embedding model, chunking, or losing data.
Status: step 1 (measure, queue routing, bulk vector writes) is written but **not deployed**. Steps marked *needs approval* wait for sign-off.

## 1. Baseline (job_events, last 24 h, measured 2026-11-07)

| | |
|---|---|
| Jobs finished | 1,636 docs, 9,051 pages, 8,614 chunks |
| Compute time (sum of stage durations) | **179 min** (~6.6 s per document) |
| Wall time first start to last finish | 2,838 min |
| Peak hours | 531 / 407 / 285 docs per hour (about 9 docs/min while running) |
| Idle gaps over 1 min | 197 gaps, 22,105 min in total |

Compute by stage (min): EMBEDDING 62.3 (avg 3.1 s) | OCR_RUNNING 49.6 (p50 0.04 s, p95 13.6 s: most files are native text) | NORMALIZING 21.5 (LibreOffice) | LAYOUT 13.8 | EXTRACTING 12.6 | everything else under 5 each.

What this says:
1. **The pipeline is idle about 94% of the wall time.** When it runs it does ~500 docs/hour. The gaps come from retries/backoff and from the pipeline being paused/parked (the dashboard pipeline control, `WATCHER_RECOVER=false`). Making stages faster only helps the busy 6%.
2. **Failures cause the long waits.** Each retry waits 10 s, 40 s, then 160 s.
   - `VALIDATING`: 191 x `OSError [Errno 5] Input/output error` on `/data/processing/...` (the `F:` Docker file share).
   - `EXTRACTING`: 137 x `ValueError: document closed` (28 jobs dead-lettered). Cause: in `extract_stage.py` `extract()`, `set_aside_photo_pages(document, ...)` runs after the `with fitz.open(...)` block has closed the document. It fails for every PDF that has a photo-only page. Fix = move that call (and the lines before it) inside the `with`. Not applied yet: it changes what gets indexed for those files.
   - `CHUNKING`: 27 x `ConnectionError huggingface.co`. `tokens.py` loads the tokenizer by name, so every process start calls the HF hub. Setting `HF_HUB_OFFLINE=1` stops that, once the model and tokenizer are confirmed to be in `/models`.
3. Compute order of cost: embedding, then OCR, then normalising (conversion). My earlier claim that OCR dominates is true only for scanned files (p95), not on average.

## 2. Done in this step

| Change | Files |
|---|---|
| `publish_job(job_id, queue=JOBS_QUEUE)`: old callers unchanged. Fixes the `runner.py` call that passed two arguments. | `core/queueing.py` |
| Hand-off to the next stage's queue is published **after** the job lock is released (before, the next worker could hit the lock and wait 10 s in the retry queue). | `pipeline/runner.py` `run_job` |
| `run_pipeline` returns the next queue; a job publishes only its next required stage. Native-text files skip the OCR queue (`stage_is_noop`). | `pipeline/runner.py` |
| Queues `ingest.ocr`, `ingest.embed`, `ingest.index` (durable, dead-letter to `ingest.dead`). Retry delay jitter (50-100%). Per-queue prefetch (OCR 1, embed 2, index 5; `WORKER_PREFETCH`). | `core/queueing.py`, `workers/worker.py` |
| Compose: `worker-ocr`, `worker-embed`, `worker-index` plus `STAGE_QUEUES_JSON`. | `docker-compose.yml` |
| Embeddings written with one binary `COPY` into a temp table + one `UPDATE ... WHERE embedding IS NULL`; chunk inserts pipelined with `executemany`; Redis cache writes pipelined. Write batch `EMBED_WRITE_BATCH=256`, model batch `EMBED_MODEL_BATCH=16` (unchanged). | `db/vector_copy.py`, `db/chunks_repo.py`, `pipeline/embed_stage.py`, `core/config.py` |
| Benchmark SQL and harness. | `tools/stage_timings.sql`, `tools/benchmark_ingest.py` |
| Tests (9, pass): publish routing, hop logic, no-OCR bypass, lock-before-publish, retry jitter, binary vector layout. | `tests/test_queue_routing.py`, `tests/test_vector_copy.py` |

Idempotency: a retried embedding batch rewrites nothing (`embedding IS NULL` guard); `replace_chunks` still deletes then inserts in one transaction, and `UNIQUE (document_version_id, chunk_index, embedding_model_version)` already exists, so no schema change was needed.

### Queue routing design
`STAGE_QUEUES_JSON` maps stages to queues; every unmapped stage stays on `ingest.jobs`. Hops: `jobs` (validate...extract) -> `ocr` (OCR_RUNNING only) -> `jobs` (quality...chunk) -> `embed` (EMBEDDING) -> `index` (INDEXING, VERSION_CLEANUP, ACCEPTANCE_TESTING). Each hop writes an INFO event "queued for <queue>", so queue wait = gap between that event and the next STARTED (query 2 in `stage_timings.sql`). A message reaching the wrong queue (retry, manual retry, restart) is simply routed on to the right one. Stages are never reordered or removed.

## 3. OCR parallelization plan (not implemented)
Current: `ThreadPoolExecutor(OCR_MAX_WORKERS=2)`, Tesseract pinned to 1 thread, up to 3 attempts per page. Attempts 2 and 3 both use (boosted dpi, aggressive) so the identical image is rendered and denoised twice.
1. **Reuse work between attempts**: cache the preprocessed image per (dpi, aggressive) for the page. Zero quality change, removes one render + denoise from every failing page.
2. **One PDF handle per worker thread** (thread-local, opened once per job). PyMuPDF documents are **not thread-safe**, so one shared handle across threads is not an option.
3. **Cheap first**: attempt 1 = 300 dpi, `--psm 3`, current light preprocessing, skip the 33-rotation skew search (use a projection-variance estimate on a downscaled image, ±3°). Attempt 2 = alternate language / psm. Attempt 3 = denoise + full deskew. Keep `is_good_enough` as the gate.
4. **Workers** = `OCR_MAX_WORKERS` default `max(1, cpu_count - 1)`, still configurable; keep `OMP_THREAD_LIMIT=1`. Memory guard: each worker holds ~100-150 MB at 4200 px.
5. **Page cache** in Redis keyed `sha256(file_hash, page, dpi, psm, lang, preprocess-version)` -> OcrResult JSON (also speeds re-OCR and reprocess).
6. **Order and partial failure**: results are written per page (already true: only `needs_ocr` pages are redone on retry).
Quality gate before enabling 1-5: run the benchmark sample under old and new settings and compare mean/p10 OCR confidence, count of NEEDS_REVIEW pages, and the retrieval check (`services/retrieval_check.py`). Ship only if equal or better. *Needs your go-ahead.*

## 4. Database
- **Now**: HNSW index kept; writes batched (256/transaction). No schema change.
- **Bulk backfill** (the remaining ~3,255 case files): drop `ix_chunks_embedding_hnsw`, load, then `CREATE INDEX CONCURRENTLY ix_chunks_embedding_hnsw ... USING hnsw (embedding vector_cosine_ops)` (set `maintenance_work_mem` high for the build). Search is a sequential scan while it is dropped. *Needs approval (index change on production data).*
- Not done yet: connection pool (`psycopg_pool` is a new dependency), buffered OCR progress events, structured per-stage CPU/queue metrics, readiness endpoint, queue-depth backpressure in the watcher, chunker tokenizing once. Order by measured payoff after the first benchmark.

## 5. Benchmark procedure
1. `docker compose exec -T postgres psql ... < backend/app/tools/stage_timings.sql` for the live picture.
2. `docker compose exec api python -m app.tools.benchmark_ingest run --scanned 5 --native 5 --label baseline` (dry run prints the sample ids), then re-run with `--document-ids <ids> --confirm`. Save the printed JSON.
3. Apply one optimisation, restart, repeat with the same ids and a new `--label`. Compare docs/pages/chunks/embeddings per minute and the stage table.

## 6. Rollout and rollback
Nothing runs the new code until the containers are recreated. Order: (1) recreate `worker` with the new image/mount, `STAGE_QUEUES_JSON` unset, to confirm no behaviour change; (2) `docker compose up -d` with the three new workers and the mapping. **Rollback**: let `ingest.ocr`, `ingest.embed` and `ingest.index` drain (RabbitMQ UI, port 15673), then remove `STAGE_QUEUES_JSON` from the compose environment and recreate, so everything runs on `ingest.jobs` again. Do not stop the stage workers while those queues still hold jobs: nothing else consumes them. The bulk write can be reverted by restoring the old `set_embeddings` loop (`git diff` shows it).

## 7. Assumptions and risks
- Host CPU count and RAM are unknown. OCR workers (about 2 cores) and the embedding worker (`TORCH_THREADS=4`) now run at the same time, so check `docker stats`; lower `TORCH_THREADS` or `OCR_MAX_WORKERS` if the host is saturated.
- Embed prefetch 2 means a second job can sit unacked behind a long one; with several embed replicas set `EMBED_PREFETCH=1`.
- The binary COPY format matches pgvector's `vector_recv` (dim, 0, big-endian float32); it was unit-tested for layout, but the live database check is pending (Docker was down).
- `Errno 5` on the `F:` bind mount is an infrastructure problem; moving `DATA_DIR`/work dir to a WSL2 or local path is the fix and affects where case files live. *Needs your decision.*
