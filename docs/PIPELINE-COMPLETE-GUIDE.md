# Lawyer AI ingestion pipeline: the complete guide

Written 9 Nov 2026, after the full reload of all case files. Plain language, one document.
For the tool-by-tool list (versions, libraries) see `PIPELINE-MASTER.txt`. For the file-by-file numbers see
`ingestion-report-2026-11-09.md`. No passwords or keys here: secrets live only in `.env`.

---

## 1. What the pipeline does, in one paragraph

You give it case files (Word, PDF, scans, photos, spreadsheets, mostly Tamil and English). It checks each file, reads it
page by page (OCR for scans), repairs old Tamil fonts, cuts the text into chunks of about 400-500 words-pieces (tokens),
turns each chunk into a list of 768 numbers (a **vector**) with a local AI model, and stores text, vectors and details
(**metadata**) in PostgreSQL. Everything runs on your laptop; no client text goes to the internet. A dashboard shows every
file and every problem. It **stores** the text; it does not answer questions yet (search is a future module).

## 2. The result today

| | |
|---|---:|
| Source files | 3,255 (3,316 rows with files unpacked from zips) |
| **Documents in the vector DB (searchable)** | **1,961** |
| Chunks / vectors | 36,042 / 36,042 (every chunk has its vector) |
| Pages read / searchable | 19,423 / 18,332 (94.4%) |
| Duplicates (content already stored) | 325 |
| Photos and ID images held for a person | 806 |
| Failed or rejected (empty, password-protected, junk) | 30 |
| Quality scorecard | 97.3 (A) |
| Tests | 157 pass |

"Partly in the vector DB" means a document is stored but a few of its pages are held for review.

## 3. The journey of one file (20 stages)

```
 drop in "incoming" ──► watcher claims it ──► job created
                                   │
   1 VALIDATING      is it a real, safe, non-empty file? (temp/empty/encrypted are rejected)
   2 NORMALIZING     Word/Excel/image -> PDF or pages (LibreOffice)
   3 DUPLICATE_CHECK same bytes or same text already stored? then skip it
   4 VERSION_CHECK   is this a new version of a stored document?
   5 JOB_CREATED     register the document and version
   6 EXTRACTING      read each page: native text, old-font repair, symbol-font decoding, blank/photo pages set aside
   7 OCR_RUNNING     OCR only the pages that need it (Tesseract English+Tamil, up to 3 attempts)
   8 OCR_QUALITY     score every OCR page: accepted / review / needs review
   9 CLEANING        remove repeated headers and footers, tidy text
  10 LAYOUT          reading order, columns, tables
  11 STRUCTURING     headings, sections, annexures
  12 PARAGRAPH_GROUPING   join lines into paragraphs
  13 CHUNKING        cut into 400-500 token chunks + add the metadata (case, court, type...)
  14 CHUNK_QUALITY   drop empty, duplicate and garbled chunks
  15 EMBEDDING       local AI model -> 768-number vector per chunk
  16 INDEXING        check every chunk has a vector
  17 VERSION_CLEANUP keep the old version until the new one passes
  18 ACCEPTANCE_TESTING  13 automatic checks; a new version goes live only if they pass
  19-20 DETECTED / COMPLETED   (the start and the end)
```

Every stage writes an event (visible in the dashboard); every failure is written to the errors table; a job can stop
and later resume at the stage it reached.

## 4. The machines (13 containers)

| Container | Job |
|---|---|
| `api` | The one API for the dashboard (`localhost:8000`) |
| `dashboard` | The web screens (`localhost:5173`, shared by the ngrok link) |
| `watcher` | Notices new files in `incoming` and creates jobs |
| `worker` x3 | The main workers: everything except OCR, embedding and the final checks |
| `worker-ocr` | OCR only (one job at a time, 2 pages in parallel) |
| `worker-embed` | Embedding only (the AI model on the CPU) |
| `worker-index` | Index, version cleanup, acceptance tests |
| `postgres` | The database (text, vectors, metadata, jobs, audit log) |
| `redis` | Locks, worker heartbeats, a vector cache (same text is never embedded twice) |
| `rabbitmq` | The queues: `ingest.jobs`, `ingest.ocr`, `ingest.embed`, `ingest.index`, retry queues, dead-letter queue |
| `ngrok` | The public link to the dashboard |

A job hops between queues: main -> OCR -> main -> embed -> index. A hop goes to the **end** of the queue, so a long
queue makes a finished-OCR job look "stuck" for a while. A job a worker crashed on is retried and, after three crashes,
parked in the dead-letter queue instead of looping forever.

## 5. Where everything lives

| What | Where |
|---|---|
| Your original files | `F:\Lawyer Ai\layersdata\extracted` (never changed) |
| Drop folder | `F:\Lawyer Ai\data\incoming` |
| Documents that were read | `F:\Lawyer Ai\data\processed` (duplicates in `_duplicates`, shortcuts in `_shortcuts`) |
| Photos and ID images waiting for you | `F:\Lawyer Ai\data\images` (dashboard **Images** tab) |
| Rejected files | `F:\Lawyer Ai\data\quarantine` |
| Files being processed (fast local disk) | Docker volume `lawyer-ai_processing_data` |
| Old data from before the wipe | `F:\Lawyer Ai\data\_archive\20261108-122321` |
| Model files | `F:\Lawyer Ai\storage\models` |
| Per-file report (Excel) | `F:\Lawyer Ai\reports\ingestion-report-2026-11-09.csv` |

Why a local volume for files in progress: reading a PDF from the Windows share (`F:`) was about 10x slower and gave
random read errors.

## 6. What is stored for every chunk

- **The text** and its **vector** (768 numbers, model `multilingual-e5-base`).
- **File facts:** file name, type, folder, client folder, case folder, version, pages in the file, file hash, time ingested.
- **Position:** pages (start-end), chunk number, section title, paragraph numbers, token count, content hash.
- **Case facts (best effort):** document type (petition, affidavit, letter, deed...), petition title (and whether it came
  from the heading or the file name), case number(s), court, petitioner, respondent, document date.
- **Chunk facts:** language (Tamil / English / mixed), has a table, contains an Aadhaar or PAN-like number (flag only).
- **Quality:** a verdict (ok / suspect) and a score.

Case facts are empty when the document has none: most files are letters, deeds and notices, not court filings.
Dashboard: open a document -> **Compare** tab -> **Details** -> tabs **Chunk / File / Case**.

## 7. Special handling

- **Duplicates:** the same file, or the same text in another format (`.pdf` and `.docx`), is stored once.
- **Versions:** a new version replaces the old only after the acceptance checks pass; if they fail, the old stays live.
- **Old Tamil fonts:** converted to Unicode (22 converters). PDFs whose font hides syllables behind stray symbols are
  decoded by learning the symbols from the file itself, checked against an independent OCR reading.
- **OCR:** English+Tamil, up to 3 attempts per page, a confidence score per page. Poor pages are held for a person.
- **Photos and JPGs:** each image is read quickly. A text document goes through the pipeline; a photo or an ID card is
  held in the Images tab for a person to say OK or Not OK.
- **ID cards:** short pages that look like PAN, Aadhaar, licence, voter ID or passport are held back and never indexed.
- **Blank pages:** skipped (nothing to read), not flagged as errors.

## 8. How good is it (measured, 9 Nov 2026)

| Area | Result |
|---|---|
| Readable text | 33,038 of 36,042 chunks clean; 3,004 (8%) doubtful (was 18%); 0 unreadable |
| Tamil | 2,443 chunks in 29 documents still miss a letter (was 5,570 in 27) |
| Pages | 94.4% searchable; 470 skipped on purpose (blank/photo/no text); 617 held for a decision; 4 OCR failures |
| Metadata by document | client folder 90%, document type 76%, date 57%, court 27%, case number 8% |
| Privacy | 247 documents contain Aadhaar/PAN-like numbers (flagged, still stored) |
| Search test (vector similarity only) | right chunk in the top 5 about 18% of the time; tables 0% |

The search test is a warning for the future search module, not a grade for the pipeline: vector search alone is weak at
names and numbers. Keyword search next to it is the likely fix.

## 9. How fast is it, and why

- The full reload of 3,244 files took about 4 hours of actual processing.
- The slowest part is **embedding**: the AI model on a laptop CPU, about 0.5-2 seconds per chunk (125-360 chunks a
  minute when the cache helps). No GPU, so more workers cannot speed it up; 4 CPU threads is the best setting.
- OCR is the next heaviest and already uses most CPU cores.
- A vector cache (Redis) means unchanged text is never embedded twice.
- The F: share is slow (about a second per small file); files in progress live on a local volume, and files are copied
  8 at a time.

## 10. What went wrong and was fixed (so it does not come back)

| Problem | Cause | Fix |
|---|---|---|
| Pipeline idle 94% of the time | A job crashed the worker 53 times in a loop | PDF lock + a crash counter that parks a job after 3 crashes |
| Worker crash on scanned PDFs | PyMuPDF is not thread-safe; two OCR threads opened a PDF at once | One shared lock around every PDF open/render |
| 137 extraction errors | Photo-page step ran after the PDF was closed | Moved inside the open PDF, with a test |
| Read errors, slow files | Windows `F:` share | Work folder on a local Docker volume |
| Tokenizer called the internet | Model files re-checked online at start | Fully offline (`HF_HUB_OFFLINE=1`) |
| 18% doubtful Tamil | Frequent symbols never learned (blank reads; a filter dropped the right meaning) | Re-read blank words alone; keep consonant+dot meanings |
| Court heading read after the parties | A centred heading counted as a "second column" | Columns need blocks side by side at the same height |
| Slow row-by-row writes | One database update per chunk | One bulk write per batch (21x faster in a test) |
| Run button hung the page | The copy ran inside the web request | Copy runs in the background, 8 files at once |
| Dashboard slow to open | Home card walked the whole `F:` share (10-14 s) | Answers from the last result, refreshes in the background |
| "Files not loaded 328" | Duplicates filed under `_duplicates` were not counted | Counter now sees them |

## 11. How to run it

- **Start the system:** switch on Docker Desktop, wait 2-3 minutes; containers start by themselves (`docker compose up -d`
  if any is stopped). Dashboard: `http://localhost:5173` (Ctrl+F5 after an update).
- **Add files:** the **Upload** page, or copy them into `data\incoming`. The watcher picks them up in about 10 seconds.
- **Load the source folder:** Overview -> Pipeline control -> **Run pipeline** (choose how many files). It copies in the
  background and also resumes parked jobs.
- **Do not press Run while the queues are busy:** the "Stuck jobs" number then only means "waiting their turn", and Run
  would queue them a second time.
- **See progress:** the Overview numbers. When everything is finished and stays finished for 20 seconds, a **"Hurray!
  We are done"** popup appears (keep the Overview page open).
- **Decide held items:** **Pages needing review** (approve or reject pages) and the **Images** tab (OK / Not OK).
- **Start over:** **Start fresh...** and type `START FRESH`. It empties the database and moves the pipeline's files to
  `data\_archive\<time>`; your originals are never touched. It refuses while jobs are running.
- **Keep the laptop plugged in and awake** during a big load; if Windows sleeps, Docker pauses.
- **Quality page:** its search check takes about 40 seconds of CPU; do not open it during a load.
- **More workers:** `docker compose up -d --scale worker=3 worker` (already 3). Back to one: `--scale worker=1`.
- **Tests:** 157 in `backend/tests` (run inside the `api` container with `pytest`).
- **Per-stage timing (SQL):** `backend/app/tools/stage_timings.sql`. Benchmark: `python -m app.tools.benchmark_ingest`.

## 12. Known gaps and what to do next

1. **Personal ID numbers:** 247 documents contain Aadhaar/PAN-like numbers. Redact them before anyone searches.
2. **Tamil gaps:** 2,443 chunks in 29 documents still miss a letter (other symbol fonts).
3. **617 held pages / 860 images:** need a person's decision.
4. **228 uncertain tables:** held for review.
5. **Search:** not built. Build keyword + vector search together; this needs approval and a retrieval check.
6. **Metadata:** about 478 documents have no clear type; parties lists with several names keep only one.
7. **Safety for real production:** run on a Linux server (not a laptop with Docker Desktop), test a database backup and
   restore, add alerts for stuck queues and restarts, push the code to a remote repository (it is only on this laptop).

## 13. Plain-words glossary

- **Chunk:** a piece of a document (about a page) that is stored and searched on its own.
- **Vector (embedding):** 768 numbers that capture the meaning of a chunk, so similar text has similar numbers.
- **OCR:** reading text from a picture or scan.
- **Metadata:** facts about a chunk (file, case, court, date, language...).
- **Queue:** a waiting line of jobs; each worker takes the next one.
- **Held page:** a page kept out of the database until a person approves it.
- **Dead-letter queue:** where a job goes after it fails too many times.
- **HNSW index:** the structure inside PostgreSQL that makes vector search fast.

## 14. Code state

Branch `feature/ingestion-throughput`, 16 commits on top of `main`, all committed, **not pushed** to any remote.
Rating: the pipeline itself about 8 / 10; the whole system as a production service about 6.5 / 10 (see section 12, item 7).
