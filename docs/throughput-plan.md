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

### 1b. Root cause found: a poison-pill job was crash-looping the worker
Job 2156 (`Sc an.pdf`, 5 scanned pages) started `OCR_RUNNING` **53 times between 04:49 and 13:16 UTC** on 2026-11-07. Docker showed the worker dying with exit code 139 (segmentation fault). Reproduced in a throwaway process with `faulthandler`: with `OCR_MAX_WORKERS=2`, two threads call `fitz.open` in `render_gray` at the same moment and **MuPDF segfaults** (PyMuPDF is not thread-safe). RabbitMQ then redelivers the unacknowledged message to the restarted worker, which crashes again. Any multi-page scan can trigger it, so this is a likely cause of much of the idle time and "locked by another worker" re-queues.
Fixed: `pipeline/pdf_lock.py` (one lock around every PDF open/render done from OCR threads; Tesseract and image clean-up still run in parallel) and `workers/crash_guard.py` (a redelivered job's crash count is stored in `meta.worker_crashes`; after more than `MAX_RETRIES` deaths it is dead-lettered instead of looping). After restarting the worker, job 2156 finished all stages and the worker has had 0 restarts since.
**This changes the OCR plan below:** raising `OCR_MAX_WORKERS` is only safe with that lock; real CPU scaling needs OCR in separate processes (or one PDF render process feeding Tesseract workers).

### 1c. What the F: mount costs (measured, same 5-page scan)
Open + render page 1 at 300 dpi: **4.4-5.7 s from the F: bind mount, 0.57 s from the container's local disk** (about 10x). Full single-attempt OCR of one page: 10-30 s of which 5-21 s was the render. Data is small: `processing/` 0.17 GB (almost all `.work`), `processed/` 0.64 GB, so moving the active folders to a Docker volume is cheap. F: itself is a healthy NVMe SSD; the `Errno 5` errors come from the Windows file share, not the disk.

### 1d. Deployed 2026-11-07 (evening) and measured
- Live now: `/data/processing` on the local volume `lawyer-ai_processing_data` (1,400 files / 174,689,636 bytes copied and verified identical; the F: copy is untouched as a backup), queue split (`worker`, `worker-ocr` x1 with `OCR_MAX_WORKERS=2`, `worker-embed` x1, `worker-index` x1), `HF_HUB_OFFLINE=1`, memory caps 3g (OCR) / 4g (embed). Local PDF open+render: 0.12 s.
- Same 10-document sample (`app.tools.benchmark_ingest`, embedding cache cleared): single queue 7.57 min (1.32 docs/min, 10.6 pages/min, 6.1 embeddings/min) -> split + local volume 6.39 min (1.57 docs/min, 12.5 pages/min, 7.2 embeddings/min), **+19%**. Per-stage times rose because ten jobs now overlap and compete for CPU (OCR alone used ~12 cores).
- 30-minute monitor (`scratchpad/monitor-split.log`): 0 failed/retried events, 0 processing errors, 0 worker restarts, 1-2 DB connections, queues drained, dead-letter queue unchanged (28 old).
- Limit of this benchmark: re-running an already-ingested file reads it from the F: archive (`processed/`), so it understates the storage gain; new files claimed from `incoming/` are processed on the local volume.
- **Embedding profile** (host CPU: Intel i5-13420H laptop, 4 P + 4 E cores, AVX2 only, no AVX-512, no GPU): about 2 s per 512-token chunk (260 tokens/s), and that is the hardware ceiling for fp32 `multilingual-e5-base`. Raw matmul peaks at 4 threads (88 GFLOPS), falls at 8 (69) and collapses at 12 (14); a real encode of 8 chunks takes 38 s on 1 thread, 16.6 s on 4, 16.6 s on 8, 21.6 s on 12. The current `TORCH_THREADS=4` is already the best setting. More threads or a bigger batch will not help; running OCR and embedding at once makes each slower.
- Model load takes about 40 s from the F: models folder on every embed-worker start (the first job pays it). Copying `/models` to a local volume would remove that.
- Anything that makes embedding itself faster (smaller model, int8 or ONNX, GPU) changes the vectors: needs a retrieval evaluation and your approval.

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
2. **PDF access stays serialised** (`PDF_LOCK`, done). One shared handle across threads is not an option: MuPDF is not thread-safe (see 1b). Cheapest safe speed-up: render a page once under the lock and reuse it for every attempt.
3. **Cheap first**: attempt 1 = 300 dpi, `--psm 3`, current light preprocessing, skip the 33-rotation skew search (use a projection-variance estimate on a downscaled image, ±3°). Attempt 2 = alternate language / psm. Attempt 3 = denoise + full deskew. Keep `is_good_enough` as the gate.
4. **Workers** = `OCR_MAX_WORKERS` default `max(1, cpu_count - 1)`, still configurable; keep `OMP_THREAD_LIMIT=1`. Memory guard: each worker holds ~100-150 MB at 4200 px.
5. **Page cache** in Redis keyed `sha256(file_hash, page, dpi, psm, lang, preprocess-version)` -> OcrResult JSON (also speeds re-OCR and reprocess).
6. **Order and partial failure**: results are written per page (already true: only `needs_ocr` pages are redone on retry).
Quality gate before enabling 1-5: run the benchmark sample under old and new settings and compare mean/p10 OCR confidence, count of NEEDS_REVIEW pages, and the retrieval check (`services/retrieval_check.py`). Ship only if equal or better. *Needs your go-ahead.*

## 4. Database
- **Now**: HNSW index kept; writes batched (256/transaction). No schema change.
- **Bulk backfill** (CORRECTION: the earlier "3,255 remaining" was stale. Checked against `data/`: only about 930 of the 3,255 extracted files are unprocessed, 843 of them .jpg photos, so a bulk HNSW rebuild is probably not worth it): drop `ix_chunks_embedding_hnsw`, load, then `CREATE INDEX CONCURRENTLY ix_chunks_embedding_hnsw ... USING hnsw (embedding vector_cosine_ops)` (set `maintenance_work_mem` high for the build). Search is a sequential scan while it is dropped. *Needs approval (index change on production data).*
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
