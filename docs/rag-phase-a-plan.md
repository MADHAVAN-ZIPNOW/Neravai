# Phase A implementation plan: retrieval orchestration (for approval, no Phase A code yet)

Scope is exactly what you approved: ordered stage pipeline over a typed context, feature flags with a safe "off" behaviour for every stage, retrieval orchestrator, per-search timeout and
global deadline, retry with backoff and jitter, circuit breaker, partial-result fallback, freshness / live-version enforcement, source authority ranking, evidence sufficiency check,
refinement loop (max 2), simple planner (original question plus filters), and the new endpoint `POST /api/v1/rag/answers`.
Not in Phase A: Phases B-E, any model call, the reranker implementation (only its interface and a no-op), ColBERT and multi-vector (registered, off), threshold tuning (needs 15 approved questions).

## 1. What the live data told us (aggregates only, collected today)

| Measurement | Result | What it changes |
|---|---|---|
| Live corpus | 36,048 chunks, 1,962 active documents, tag `e5-base-v1` | benchmark size is right |
| Chunk language | **Tamil 75.8%** (27,342 chunks, 797 docs), English 22.2% (8,004; 1,245 docs), mixed 1.9% (702; 207 docs) | Tamil is the main language, not an edge case |
| **Land records** | **52 documents supply 20,809 Tamil chunks (76% of Tamil, 58% of the whole corpus), 98.8% of them tables** | one document type can flood any Tamil result list: a per-document cap is needed (question 1); evaluation must be stratified by document type; non-land Tamil chunks are rarely tables (0-16%) |
| Gemma tokens per chunk | Tamil mean 347 (p90 418), English 418 (p90 560), mixed 338 (p90 635); Gemma/e5 ratio 1.06 / 1.08 / 1.23 | **my earlier worry was wrong**: Tamil is not 2-3x more tokens; with 2,700 evidence tokens about 6-8 chunks fit (Tamil 6.5-7.8, English 4.8-6.5, mixed 4.3-8.0 depending on size) |
| Drafting | 45 candidates drafted read-only (20 EN, 20 TA, 5 mixed) from 44 documents; none saved, none approved | Excel export waits for reviewer names |

## 2. Module layout (all new, under `backend/app/rag/`; each file about 250 lines or less)

```
models.py        Pydantic v2 frozen models: RagRequest, RagContext, SearchPlan, SearchRun, Candidate, EvidenceVerdict, RefinementStep, RetrievalResult, RagAnswer
settings.py      RagSettings (typed, validated, env-driven)
pipeline.py      Stage protocol, StageRunner, RagPipeline (the ordered stage list), trace events
container.py     composition root: builds adapters, wires stages; tests build their own with fakes
retrieval/
  planner.py       SimplePlanner (question + filters -> SearchPlan); plan validation
  retrievers.py    Retriever protocol + Dense, Sparse (and the metadata-filtered variants), ColBERT, MultiVector adapters over the existing search functions
  resilience.py    CircuitBreaker, retry_with_backoff, run_with_deadline, ConnectionProvider
  orchestrator.py  RetrievalOrchestrator: concurrent searches, deadlines, retries, breakers, partial results, telemetry
  fusion_stage.py  wraps the existing ResultFusionService (normalise, group, dedupe, RRF) and the Reranker slot (no-op)
  freshness.py     as-of handling and a live-version re-check of candidates
  authority.py     AuthorityPolicy + AuthorityScorer
  sufficiency.py   SufficiencyChecker + ConflictDetector hook (null)
  refinement.py    RefinementLoop (deterministic refinements, max 2)
backend/app/api/rag.py   thin router: POST /api/v1/rag/answers
```
Existing code is **not changed** except two small, tested additions to `app/search`: an `as_of` filter field and its SQL condition (section 3.6).

## 3. Design

**3.1 Pipeline.** `Stage` = `name`, `enabled(settings) -> bool`, `run(ctx) -> ctx`. `StageRunner` runs the enabled stages in order, times each, appends a trace event (stage, status, latency, counts, error type; never text).
Failure policy per stage: *required* stages (retrieve, fuse) stop the pipeline with a typed error; *optional* stages (authority, refinement) are skipped, the context is marked `degraded`, and the reason is recorded. Everything a stage needs comes from `RagContext`
and injected interfaces. Phase A stage order: `plan -> retrieve -> fuse -> [rerank slot, off] -> freshness check -> authority -> sufficiency -> (refine -> retrieve -> fuse ... max 2) -> result`. Later phases add stages without changing the runner.

**3.2 Planner (simple).** Original question plus the caller's filters become one plan: methods `dense`, `bm25`, and `metadata_dense`, `metadata_bm25` only when filters are present; `top_k` per search (default 30); `colbert` / `multivector` are added only if both their existing flags and `RAG_SEARCH_PLAN` say so (default no).
Plan validation: only known methods, `1 <= top_k <= 100`, at most `RAG_MAX_VARIATIONS` (Phase B will add variations). Every search receives the **same** `SearchFilters` object, including the user's `AccessScope`, so no variation or refinement can widen access.

**3.3 Orchestrator.** Each search runs in a worker thread with its own connection (`ConnectionProvider`, default the existing `db()`), `SET LOCAL statement_timeout` equal to its timeout so Postgres cancels a slow query (threads cannot be killed), and a result
that arrives after the global deadline is discarded. Query embedding is its own dependency with its own breaker; if it fails, the dense methods are skipped and BM25 continues (the configurable fallback map: `dense -> {bm25, metadata_bm25}`).
Deadlines: global 2,000 ms, per search 1,200 ms (the remaining global time caps it). Retry: at most one, only for transient errors (connection loss, deadlock, serialization failure), exponential backoff with full jitter (50 ms base), never for timeouts, bad SQL or cancellation.
Output `RetrievalResult`: ranked lists per method, one `SearchRun` per attempted search (method, status `ok|timeout|error|circuit_open|skipped`, latency, hit count, attempts, error type, breaker state), `degraded`, `failed_components`. All searches failing returns a typed `RetrievalUnavailable`; the model is never called without evidence.

**3.4 Circuit breaker.** One per dependency (`embedding`, `dense_sql`, `sparse_sql`, `colbert`, `multivector`). Opens after 5 failures in 30 s, stays open 20 s (calls are skipped at once, status `circuit_open`), then half-open lets one probe through; success closes it, failure re-opens it.
Thread-safe, injectable clock, state changes logged with the reason (error type only) and counted.

**3.5 Fusion.** The lists of all searches go through the existing `ResultFusionService` unchanged (normalise, group, exact dedupe, RRF, near-duplicate suppression). The reranker slot sits after it with a `NoopReranker`; the real reranker comes only after its evaluation.

**3.6 Freshness.** The live tag and ACTIVE version rules already hold in every SQL query and again in the final visibility check. Added: `as_of` (a date). Superseded versions' chunks are **deleted** when a new version activates, so a historical version cannot be searched; `as_of` therefore means
"only versions indexed on or before that date" (`document_versions.indexed_at <= end of day`), implemented as an `as_of` field on `SearchFilters` with one SQL condition in the shared version join, tested on every method. The response states `as_of_applied` and this limit. There is no expiry concept in the schema, so
`RAG_MAX_VERSION_AGE_DAYS` (default 0 = off) is the only expiry control. Deleted documents and unreviewed pages are already absent from the chunk table.

**3.7 Authority.** `authority = weighted mean` of five components in [0, 1]: document type weight (judgment/order high, petition medium, notice/letter low), court level (Supreme > High > District/Sub > Magistrate/Family > unknown), official vs draft (inferred from document type and a "draft" marker in the file name), recency (half-life decay on the
document date), and a configurable source-reliability map by folder. The adjusted score is `rrf_score x (1 + max_boost x (2 x authority - 1))`, with `max_boost` 0.25, so authority can move a chunk by at most +-25% and never replaces relevance. Each candidate keeps its components for explanation; the whole stage can be switched off. Weights ship as **untuned defaults**, labelled as such, until lawyers have approved questions.

**3.8 Sufficiency.** Deterministic. Signals: number of fused candidates that pass an evidence test (found by two or more methods, or query-term coverage at or above a threshold, or dense similarity at or above a threshold), union term coverage of the top chunks, and the filters (a filter that returns nothing is reported as "filters too narrow"). Raw e5 cosine is narrow and weakly discriminative, so agreement between methods and lexical coverage carry more weight than similarity.
Verdicts: `sufficient`, `insufficient`, `conflicting` (only through the `ConflictDetector` hook, null until Phase D), `needs_clarification` (no usable content words in the question). Each verdict has reason codes and the uncovered terms that feed refinement. **Thresholds are untuned defaults and are labelled so in every response and trace until 15 approved golden questions exist; a calibration command comes with the evaluation extension.**

**3.9 Refinement.** At most 2 iterations (hard cap, configurable only downward). Deterministic strategies in order: `keyword_focus` (drop question words, keep content words, numbers and case numbers exactly as written) and `widen_depth` (candidate depth x2, capped). It never invents terms, never changes or relaxes the user's filters or access scope, and never calls a model.
New lists join the earlier ones as extra query ids and are fused together. It stops when the verdict is sufficient, after 2 iterations, when an iteration adds no new chunk (no progress), or when the total retrieval budget (default 6,000 ms) is spent. Every iteration (strategy, query hash, verdict, counts) is traced.

**3.10 Telemetry and trace (Phase A level).** One in-memory `RagTrace` per request with a `trace_id`, returned in the response and written as one structured log line: stage timings, searches, breaker states, fusion counts, authority breakdown, verdict, refinement steps, degraded flags.
It holds ids, counts, hashes and codes, never question or chunk text. Storing traces (table) and Prometheus metrics are Phase E; the `TelemetrySink` interface is created now so they plug in.

**3.11 Endpoint (interim, flagged off by default).** `POST /api/v1/rag/answers` with your request `{question, conversation_id, history, filters}` (plus optional `options.as_of`). The petition endpoint is untouched. Phase A has no generation, so the response is an honest interim: `status` is one of
`evidence_ready` (verdict sufficient: `answer` is null, `evidence` lists the chunks), `insufficient`, `conflicting`, `needs_clarification` (each with a `refusal` and next steps), `unavailable` (all retrieval failed) or `degraded` flag set alongside. It also returns `retrieval {methods_used, degraded, failed_components, as_of_applied}`, the sufficiency verdict and `trace_id`.
`source_url` in citations/evidence stays null in Phase A: the existing viewer route has no access check and no `version`/`page`/`chunk` handling, so I will not emit links until Phase D builds and tests the validated, ACL-aware viewer (404/403 without revealing existence), using your format `/api/documents/{id}/viewer?version=&page=&chunk=`.
The flag `RAG_ENDPOINT_ENABLED` (default false) keeps the half-finished contract off in production.

## 4. Configuration (`RAG_` prefix; typed and validated at start-up, bad values stop the app)

`RAG_SEARCH_PLAN` (dense,bm25,metadata_dense,metadata_bm25) · `RAG_SEARCH_TOP_K=30` · `RAG_SEARCH_TIMEOUT_MS=1200` · `RAG_RETRIEVAL_DEADLINE_MS=2000` · `RAG_RETRY_MAX=1` · `RAG_RETRY_BASE_MS=50` · `RAG_BREAKER_FAILURES=5` · `RAG_BREAKER_WINDOW_S=30` · `RAG_BREAKER_OPEN_S=20` · `RAG_FALLBACK_MAP` ·
`RAG_AUTHORITY_ENABLED=true` · `RAG_AUTHORITY_WEIGHTS` · `RAG_AUTHORITY_MAX_BOOST=0.25` · `RAG_AS_OF_ENABLED=true` · `RAG_MAX_VERSION_AGE_DAYS=0` · `RAG_MIN_EVIDENCE_CHUNKS=2` · `RAG_MIN_TERM_COVERAGE`, `RAG_MIN_DENSE_SIMILARITY` (untuned) ·
`RAG_REFINEMENT_ENABLED=true` · `RAG_MAX_REFINEMENTS=2` · `RAG_TOTAL_RETRIEVAL_BUDGET_MS=6000` · `RAG_RERANK_ENABLED=false` · `RAG_ENDPOINT_ENABLED=false`. Existing `FUSION_*`, `SEARCH_*`, `EVAL_*`, `SEARCH_COLBERT_ENABLED=false`, `SEARCH_MULTIVECTOR_ENABLED=false` are untouched.

## 5. Tests (written with the code; every module has its own)

Unit: breaker state machine with a fake clock (open, half-open probe, recovery, thread safety); retry classification, backoff and jitter bounds with an injected random source and sleep; `run_with_deadline` with a slow fake; planner validation; plan never widens filters.
Orchestrator with fake retrievers: all healthy, one slow (timeout, partial result), one failing, embedding down (dense skipped, BM25 continues), breaker open (skipped at once), late result discarded, all failing (typed unavailable, no downstream call), telemetry content.
Database tests on the throwaway Postgres with seeded data: the real searches through the orchestrator, `as_of` on every method, staging and inactive versions never returned, the same scope on every search and refinement round.
Authority: component table tests, bounded multiplier, switched off equals no change, deterministic. Sufficiency: each verdict and reason code, thresholds from settings. Refinement: stops when sufficient, at 2, on no progress and on budget; never loosens filters; never invents terms; same scope each round.
Pipeline: flags skip stages, required-stage failure stops, optional-stage failure degrades. Endpoint: flag off returns 404, each interim status, the petition route unchanged. Whole-pipeline determinism for the same input. Mutation checks on breaker, retry classification, scope propagation and refinement limits.
A smoke measurement of end-to-end retrieval latency (p50/p95, concurrent vs sequential) on the 36k-row synthetic database; heavier benchmarks stay in the retrieval-quality Phase 5.

## 6. Exit criteria

Injected failures give partial or degraded results and never a crash or an invented answer; all-fail gives `unavailable` and no model call; refinement never exceeds 2 and never loosens a filter; every search of every round carries the identical access scope (tested); freshness and `as_of` tested on all methods; authority bounded and explained;
the endpoint is off by default and the petition endpoint is unchanged; the full suite stays green; mutation checks catch every planted bug; documentation (`docs/rag-orchestration.md`, API contract entry) written.

## 7. Order of work inside Phase A (so you can stop me after any step)

A1 models, settings, pipeline runner · A2 resilience (breaker, retry, deadline) · A3 retrievers and orchestrator · A4 fusion stage, freshness and `as_of` · A5 authority · A6 sufficiency · A7 refinement loop · A8 endpoint, container, docs, end-to-end tests, smoke benchmark.

## 8. Decisions I need

1. **Land-record flooding.** Not in your Phase A list, but I recommend adding a small **per-document cap** (for example at most 3 chunks per document in the fused candidates, configurable) because one document type is 58% of the corpus. It is a few lines in the fusion stage and is tested. Add it to Phase A, or leave it for Phase C's diversity stage?
2. **Interim endpoint.** OK to ship `POST /api/v1/rag/answers` in Phase A as the flagged-off interim described in 3.11, with `answer` empty until Phase C?
3. **`as_of` meaning.** OK that it means "versions indexed on or before the date" (historical versions are not stored)?
4. **Golden tables on the live database.** The golden tables exist only in migration `0011`, which has not run on the live database. Drafted candidates and approved questions must live in the same database as the chunks to be resolved. Allow `0010` + `0011` (both additive, lock-safe, measured at 15 s on 36k rows) to run on the live database when you are ready, or should I keep golden data in the dev database only for now? I have done neither.
5. **Reviewer names** for the Excel export: please send the lawyers' names (and emails if you want them noted); I will not export the review file, which contains client text, until then.

## 9. Decisions recorded and safeguards added (after your approval)

Decisions: per-document cap **yes** (3 chunks per document); interim endpoint **yes** (flag off, `answer` empty, `source_url` null); `as_of` = "versions indexed on or before the date"; migrations `0010`-`0011` on the live database **yes, but only after a backup in a controlled window and only when you say so**
(not run); no review export until the lawyers' names are given (not exported). Golden data enters only through the approved reviewer workflow, after `0010`-`0011` exist on the live database.

Safeguards now part of Phase A:
1. **The cap runs after fusion (and the reranker slot, and authority), never during retrieval.** Every search still returns its full top-k, so the strongest evidence is never discarded early. The highest-scored chunk of every document always survives the cap.
2. **Land records are never excluded from retrieval.** Excluding them applies only to drafting questions. Retrieval gets two configurable rules, both neutral by default until evaluation says otherwise: a per-document-type cap on the final evidence (`RAG_DOCUMENT_TYPE_MAX_CHUNKS`, for example `{"land_record": 3}`) and a per-type score weight (`RAG_DOCUMENT_TYPE_WEIGHTS`). A per-type override of the per-document cap is also available (`RAG_DOCUMENT_TYPE_CAPS`).
3. **A global evidence cap after reranking:** at most `RAG_EVIDENCE_MAX_CHUNKS` (default 8, the 6-8 range) chunks are selected as evidence. The 2,700-token budget is enforced on this *final selection* (Phase C, with the real tokenizer), not on the candidate pool; the setting `RAG_EVIDENCE_TOKEN_BUDGET` exists from A1.
4. **`as_of` with nothing indexed by that date** returns an explicit status `no_matching_version` ("no version of this document set had been indexed on or before that date"); it never falls back to newer content.
5. **Endpoint gating:** `RAG_ENDPOINT_ENABLED` defaults to false everywhere, needs the explicit flag, and **audit logging is mandatory while it is on** (the application refuses to start with the endpoint enabled and audit logging off). Each request is audit-logged with user, role, trace id, filters keys, status and latency, never question or answer text.
6. **Order of work (yours):** A1 cap + type-diversity configuration, models, settings, pipeline runner -> A2 planner/orchestrator interfaces and retry/breaker policies -> A3 freshness and `as_of` -> A4 authority and sufficiency (thresholds marked untuned) -> A5 refinement loop -> A6 flagged-off interim endpoint -> A7 live migrations after backup and your approval ->
A8 import the 45 drafts, collect 15 approved questions, then tune the sufficiency thresholds. (This renumbers the earlier A1-A8; the content of each step is as described in sections 3 and 7.)

## 10. Table-aware evidence (added to Phase A at your request)

Your five additions are accepted. What was measured first (aggregates from the live database, sampled up to 2,500 chunks per group, no text):

| Table chunks | header row recognised | consistent column count | row identifier in first column | rows per chunk | columns per row (modal) |
|---|---|---|---|---|---|
| Land records (20,701) | 87.6% | 100% | 86.9% | mean 5.0, max 9 | **mean 18.1, max 45** |
| Other Tamil (213) | 84.0% | 94.8% | 56.8% | mean 5.8 | mean 4.7 |
| English (881) | 58.7% | 95.2% | 58.9% | mean 7.9 | mean 19.8, max 83 |

**Mechanism: derive, do not store (one deviation from "store").** The ingestion chunker does not save table id, headers or row ids, and your rules are to leave ingestion unchanged and never rewrite `document_chunks`. Backfilling a JSON column across 36,000 chunks is the same kind of risk as the 113-second migration.
Chunks already carry their table rows as text (`cell | cell | cell`, one row per line, with the header row repeated when a table continues), so a deterministic parser recovers the structure at read time, always consistent with the stored text, with no migration. The result is attached to each candidate and shown in the trace (keys and counts only). If profiling ever shows the parse is too slow, a side table filled by an indexing command (like multi-vector) is the fallback. Tell me if you want persisted metadata anyway.

1. **Table-aware metadata** (`retrieval/tables.py`, A4): `TableInfo` per table chunk: document type, `table_key` (hash of document version, section and normalised header row, so the continuation of a table across chunks and pages shares a key), page range, column headers with a `header_confidence` (`high` when the first row looks like words and the column counts are consistent, otherwise `low`), column count, and rows with `row_index` and `row_id` (the first cell when it looks like an identifier, with its header). Where a value is not available it is `null`, never guessed.
2. **Header-aware serialization** (pure function, used by Phase C context building): each row becomes one line `row 3 (id 78/2): header1: value; header2: value; ...` under a provenance line (document, version, page, table key); values are copied verbatim, never reformatted. A row whose cell count differs from the headers is labelled ragged and its cells are positional; a table with low-confidence headers is serialised without header claims and is marked not answerable by column.
   With about 18 columns per row, repeating every header costs many tokens, so the helper also supports **row selection** (only rows containing the question's identifiers) and **column selection** (row id, the columns the question names, plus a few key columns); both are tested here and wired into the token budget in Phase C.
3. **Qualifying-row rule** (inside the sufficiency check, A5): a table question is one where at least half of the top candidates are table chunks or the question carries table cue words (row, column, extent, survey number, amount, and their Tamil equivalents; lists are configuration). It is sufficient only when some retrieved row contains **every identifier in the question exactly** (numbers, survey or case numbers, dates, names given in the question) and its table has high-confidence headers. Otherwise the verdict is `insufficient` with reason `no_qualifying_table_row` and next steps (give the survey number, village, document). Untuned defaults, labelled as such.
4. **Table-value validator** (pure, used by Phase D grounding): for each number, date or name the answer takes from a table, the value must be present in a selected-evidence row, under the header the answer claims, before it is accepted. Match levels: `exact` (after Unicode, whitespace and zero-width normalisation), `equivalent_form` (same value in another notation: Tamil vs Arabic digits, thousands separators, date format), `wrong_column`, `ambiguous` (several rows hold it and no row id was given), `missing`. Only `exact` is accepted by default (`RAG_TABLE_ACCEPT_EQUIVALENT=false`); the others become "not verified" and the claim is removed or the answer falls back.
5. **Fallback:** with no qualifying row the answer is `insufficient evidence`, never a fabricated value.
6. **Diversity** (already in section 9): the cap runs after fusion and reranking, so a strong land-record match can appear but, with the per-document and per-type caps, cannot take the whole evidence set.

So questions about table contents do get answers, but only when the right row and its headers were retrieved, only within the diversity cap, and only with values that appear exactly in the evidence.

**Updated order of work:** A1 cap + type-diversity configuration, models (including `TableInfo`), settings, pipeline runner -> A2 planner/orchestrator interfaces, retry and breaker -> A3 freshness and `as_of` (including `no_matching_version`) -> **A4 table parser, header-aware serializer, row/column selection, table-value validator** -> A5 authority and sufficiency (including the qualifying-row rule), thresholds untuned -> A6 refinement loop ->
A7 flagged-off interim endpoint with audit logging -> A8 live migrations `0010`-`0011` after backup and your approval -> A9 import the 45 drafts, collect 15 approved questions, tune thresholds.

## 11. Status

**A1 done and tested** (settings, models, stage runner, per-document cap, per-type weights and caps, evidence selection): 72 new tests, 12 of 12 planted bugs caught, full suite 969 passed.
Code: `backend/app/rag/{settings,models,pipeline}.py`, `backend/app/rag/retrieval/diversity.py`. All settings are validated at start-up (`RagSettings.from_env`); the endpoint cannot be enabled with audit logging off; refinement cannot exceed 2 rounds.
`TableInfo` and `TableRow` models exist; the parser, serializer and validator are step A4. A2 (planner/orchestrator interfaces, retry, breaker) is next and waits for your go-ahead.

**A2 done and tested** (retrieval orchestration): planner and orchestrator interfaces, typed `RetrievalPlan` / `RetrievalResult`, concurrent dense, BM25, metadata-filtered dense and metadata-filtered BM25, per-search timeout, global deadline, retry with exponential full-jitter backoff, one circuit breaker per retriever (plus `embedding`), fallback substitutes, degraded and unavailable marking, telemetry of codes and counts only.
Code: `backend/app/rag/retrieval/{planner,orchestrator,execution,resilience,retrievers,connections,stages}.py`. Tests: `tests/test_rag_{resilience,planner,orchestrator,retrieval_db}.py` (87 tests, 29 of 29 planted bugs caught, full suite 1056 passed, 21 skipped).
**Correction to 3.2 (filter semantics):** the caller's explicit filters and the access scope are *hard* on every search, including the unfiltered `dense` and `bm25`. Only filters *extracted* from the question (uncertain by nature) are applied solely to the `metadata_*` searches, so unfiltered searches keep full recall. A hard filter wins over a conflicting extracted one; the access scope is never replaced; a plan without an access scope, or whose metadata filters carry a different scope, is refused. Extraction is a null extractor in A2 (nothing is extracted yet).
**Semantics:** `degraded` = a planned search failed, timed out, was skipped by an open breaker, or the embedding failed. `unavailable` = no search produced a result; the pipeline stops with the `insufficient` verdict (`retrieval_unavailable`) and never builds an answer. Searches that all ran but found nothing are neither. A search recovered by retry is not degraded. ColBERT / multi-vector are not registered and give a `skipped: NotRegistered` run.
Not done (by instruction): A3 and later, Gemma, context building, citations, grounding, reranker, live migrations, threshold tuning.

**A3 done and tested** (minimum end-to-end answer path, per your A3 instruction, which replaced the earlier A3 freshness / `as_of` step): context builder with token budget from the real Gemma tokenizer, local Gemma 3 4B-it Q4_K_M through Ollama with JSON-schema structured output, versioned prompt templates (`app/rag/prompts/answer/v1`), strict system / question / evidence separation, citation validation and basic grounding in code, refusal handling, `POST /api/v1/rag/answers` (off by default), tracing and metrics. Details: `docs/rag-answer-path.md`.
Deviations from the earlier plan: `as_of` is refused (422) until freshness is built; `history` is accepted but unused; `high` confidence is disabled (`RAG_MAX_CONFIDENCE=medium`) until an entailment check exists; the answer text is composed by code from verified claims, not written by the model.

**A4 done and tested** (query intelligence, per your A4 instruction): understanding and language detection, safe entity and metadata filters, deterministic rewriting (model rewrite and translation optional, off), code-decided evidence sufficiency, one bounded refinement round (off), multi-query (off), decomposition (off). Details: `docs/rag-query-intelligence.md`. A5 has not been started.

**A5 done and tested** (retrieval quality, per your A5 instruction): evaluation harness and baseline, near-duplicate removal and section cap (on), neighbour and parent-section expansion (off), table-aware context (off), conservative compression (off), reranker evaluated (mmarco and bge-reranker-v2-m3, plus a heuristic) and left disabled. Details: `docs/rag-retrieval-quality.md`, reports in `docs/reports/`.

**A6 done and tested** (caching and observability, per your A6 instruction): query cache and answer cache (both off by default, in memory,
sealed entries, HMAC keys over every result-changing input, revalidation in SQL on every read), one trace per request with a span per stage and
step (allow-listed attributes), bounded-label metrics in JSON and Prometheus form, admin-only cache, trace and metrics endpoints. Details:
`docs/rag-caching-observability.md`. A7 has not been started.

**A7 done and tested** (evaluation, per your A7 instruction): versioned golden-question format and loader (`a7.golden.1`), 38 invented seed
questions (25 English, 8 Tamil, 5 mixed), a runner over `RagService.answer` with 11 profiles (A3 only up to A6, caches, A4 model, A5 quality),
retrieval / generation / citation / grounding / refusal / conflict / language / security / cache checks against an independent oracle,
per-question regression comparison, text-free JSON and Markdown reports with a leak guard. All results are a seed-corpus smoke test (invented
data, author labels). Details: `docs/rag-evaluation.md`, reports in `docs/reports/answer-eval/`. A8 has not been started.
