# Retrieval quality plan (evaluation, Tamil, reranker, ACL, performance)

**Status (approved).** Decisions: seed allow-all ACL rows for `viewer` and `uploader` (admin unrestricted, deny-by-default otherwise); golden data in PostgreSQL with stable anchors; Excel
review round-trip; `psycopg_pool` and `psutil` added; Tamil statistics only as aggregates, and only after the live Postgres is approved; both rerankers evaluated on CPU with Docker and Ollama stopped;
reranker stays off until the enable rule passes; every report below 100 questions is directional.
**M0: passed** (migration 15 s instead of 113 s with a concurrent writer, HNSW used, 10 of 10 planted bugs caught, 142 search/fusion tests green). **Phase 1: built and tested** (`docs/retrieval-evaluation.md`):
migration `0011`, golden models, label resolution, metrics, runner, report, comparison, Excel review, drafting, CLI, harness self-test; waiting on lawyer-approved questions before any real number can be produced.
Phases 2-5 are not started.

Scope: only the retrieval pipeline. Not in scope: auth, tenancy behaviour, rate limiting, gateway, A/B, feedback, deployment, UI, new vector
database, external AI services, **new retrieval methods**, and any change to Gemma generation, citations, grounding or answers.
ColBERT and multi-vector stay implemented and **disabled by default**. M0 (the side-table migration, benchmark, mutation check) finishes first and is not touched here.
This plan fits into the milestone order in `rag-pipeline-plan.md`: Phase 1 starts after M0 and runs beside M1-M3; Phase 5 overlaps M3-M4.

## 1. What I already know (your eight "please provide" items)

| Item | Answer |
|---|---|
| Repository | `backend/app/{api,core,db,pipeline,search,petition,services,workers}`; search code in `app/search/` (dense, sparse, hybrid, colbert, multivector, access, filters, `result_fusion/`); tests in `backend/tests/` (pytest in the backend image, throwaway-database pattern, made-up data only). New code: `app/rag/eval/`, `app/rag/retrieval/`, `app/access/`. |
| Retrieval interfaces | `dense_search(conn, vector, filters, top_k)`, `sparse_search(conn, query, filters, top_k, mode)`, `hybrid_search`, `colbert_search`, `multivector_search`; `SearchFilters(..., access)`; `ResultFusionService.fuse(...)`. Metadata filtered variants are the same functions with filters set. |
| Schema | Alembic `0001`-`0010`. `document_chunks` (content, embedding, metadata JSONB), `document_versions` (status), `documents`; `0010` adds `document_chunk_search` (full-text side table), ColBERT and multi-vector tables. |
| Test conventions | pure-logic tests plus DB tests against a throwaway database; mutation spot-checks on security-critical code; a migration-safety test forbids altering `document_chunks`. |
| Golden data | **None exists** (no eval folder, no golden file, no mention in the code). `services/retrieval_check.py` builds *synthetic* probes from stored chunks; it is a smoke check, never ground truth. |
| Tamil sample | Only file-level counts so far, from your petition library (407 petitions): **English 231 (57%), Tamil 171 (42%), mixed 5 (1%)**. Chunk-level language (the `language` field on every chunk) is in the live database; I have not read it (see question 5). |
| CPU / RAM | i5-13420H, 12 logical cores, 15.6 GB RAM; 3.3 GB available right now with the M0 benchmark running (about 4 GB when idle with no containers). 4 GB GPU, reserved for Gemma. |
| Benchmarks | Interim only. Before the fixes: dense 640 ms unfiltered (HNSW not used), migration 113 s. M0 so far: migration 15.4 s, no missing or orphan side rows. The final M0 numbers (writer latency, HNSW plan, before/after) are pending. |

## 2. Questions that I cannot answer from the repo

1. **ACL default (important).** Deny-by-default means `viewer` and `uploader` users see **nothing** until ACL rows exist. Today, with no rules, they see everything. Should the migration **seed allow-all rows for those two roles** (behaviour unchanged, tighten later), or start empty (secure but search returns nothing until you grant access)? I recommend seeding, then tightening deliberately.
2. **Reviewers and workflow.** Who are the lawyer reviewers (names, so `reviewer` is meaningful), and is a spreadsheet round-trip acceptable: I export an Excel sheet of candidate questions with proposed evidence, they mark approved / corrected / rejected, I import it? There is no review UI in scope.
3. **Where golden data lives.** I recommend **database tables** (migration `0011`: questions, relevance labels, runs, results), since the quoted evidence is client text and the data already sits in that database. Alternative: local files outside the repo. OK with tables?
4. **New dependencies.** `psycopg_pool` (connection pooling, Phase 5) and `psutil` (memory benchmark). A Tamil-Latin transliteration library only if Phase 2 measurements justify it. Approve the first two now?
5. **Tamil data.** May I read, once M0 passes and you allow the live Postgres to start, **only counts and statistics** from the live `document_chunks` (language per chunk, token lengths, case-number/court coverage) with no chunk text printed? Without that I can only report the 407-petition manifest.
6. **Small reranker.** My pick is `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (118M, multilingual, fast; Tamil coverage unproven, which is exactly what we will measure). Alternatives I excluded because they need `trust_remote_code`. Accept, or name another?
7. **Test window.** CPU reranker timing needs memory (bge-reranker-v2-m3 is about 2.3 GB in fp32). OK to run those tests with Docker and Ollama stopped, in a quiet window, so the numbers are not distorted?

## 3. Evaluation architecture (Phase 1)

```
golden questions (lawyer-approved) --> runner --> per-method ranked lists --> relevance mapping --> metrics --> report + stored run --> comparison
        ^                                  |  dense | bm25 | md-dense | md-bm25 | RRF | (rerank) | (colbert, multivector if enabled)
        | review export/import (xlsx)      v
   candidate drafts (mine, never self-approved)                      latency, duplicate rate, RRF contribution, ablations
```

**Stable relevance labels.** Chunk ids are deleted and recreated whenever a document is reprocessed, so labels keyed only by `chunk_id` rot. Each label stores the stable anchor
(document `logical_key`, page range, an evidence quote and its hash) and the chunk id as a cache. At run time labels are resolved to the *current* chunk ids (active version, overlapping
pages, quote found in the chunk). A label that no longer resolves is reported as "stale" and excluded, not counted as a miss.

**Golden dataset (tables, migration `0011`, all with `workspace_id`).**
`eval_questions` (question_id, question, language, intent, expected_answer_summary, required_entities JSONB, required_filters JSONB, acceptable_refusal, difficulty, tags TEXT[]
(case_number, date, party_judge, statute, filtered, duplicate_heavy), reviewer, review_status `draft|approved|rejected|needs_revision`, reviewed_at, notes, created_by, created_at, updated_at);
`eval_relevance_labels` (question_id, document_logical_key, page_start, page_end, evidence_quote, quote_hash, chunk_id_cache, grade 0-2, reviewer, reviewed_at);
`eval_runs` (run id, started_at, git commit, config JSON, embedding tag, dataset hash, flags, status); `eval_run_results` (run id, question_id, method, ranked chunk ids, metrics JSON, latency_ms).
Two fields are added to what you listed: `tags` (needed for the per-category reports) and graded relevance (2 = answers the question, 1 = related), so nDCG is meaningful. Only
`approved` questions are ever evaluated; `reviewed_at` and `reviewer` are required to approve (a database constraint).

**Runner (`python -m app.rag.eval run`).** For each approved question: apply `required_filters`, run each enabled method with a fixed top-k (20), fuse with the existing RRF service, optionally rerank,
resolve labels, compute metrics. Runs with the same `ACL scope` as an admin so access never hides labelled evidence. Original question only (query variations belong to the query pipeline milestones).
Subcommands: `run`, `report`, `compare`, `export-review`, `import-review`, `draft` (propose candidates with evidence for lawyers), `ci`.

**Metrics.** Recall@5/10/20, Precision@5/10, MRR, nDCG@10 (graded), hit rate, page coverage (share of required pages in the top-k), entity coverage (required entities found in the top-k text or metadata),
duplicate rate (exact and near duplicates in the top-k), latency p50/p95 overall and per method, RRF contribution (per method: share of relevant top-10 chunks it supplied, unique finds, and a
leave-one-method-out ablation showing what the fusion loses without it).

**Reports.** Markdown plus JSON, one section per language (English, Tamil, mixed) and per tag (case-number lookup, date, party/judge, statute, metadata-filtered, duplicate-heavy). Every metric shows n and a
bootstrap 95% interval; a section with fewer than 100 questions is labelled **directional**, never a pass/fail gate.

**Regression comparison.** `compare` diffs a run against the previous accepted run per metric and per segment; a drop beyond a configured threshold (default 0.03 on recall@10, nDCG@10, MRR) or a
latency p95 rise beyond 25% is flagged. CI exit code fails only when the dataset has 100 or more approved questions; below that it warns. CI itself runs a **tiny synthetic fixture** (clearly marked
synthetic) that only proves the harness works; the real golden set is local and never in CI.

**Gates** (as you set them): 15 approved questions before M3 ends; 30 before the reranker may be enabled by default; 100+ before any metric is a release gate.

## 4. Tamil diagnostic plan (Phase 2, measure before changing anything)

Tool: `python -m app.rag.eval tamil-report`. It needs the Gemma `tokenizer.json` (already approved) and the e5 tokenizer.

| # | Measurement | How |
|---|---|---|
| 1-3 | tokens per chunk for Tamil / English / mixed (Gemma and e5 tokenizers), with distribution (median, p90, max) | all live chunks, grouped by the chunk `language` field |
| 4 | average tokens per query | golden questions by language |
| 5 | tokens needed for 2, 4, 6, 8, 10 chunks per language, and how many fit in the 4096 budget | from 1-3 |
| 6-9 | recall@k, precision, MRR, nDCG for Tamil questions for dense, BM25, metadata-filtered variants, RRF | the Phase 1 runner on Tamil-tagged questions |
| 10 | reranker effectiveness on Tamil | Phase 3 |
| extra | cross-lingual: Tamil question against English documents and the reverse | Tamil/English question pairs with the same evidence |

Checks of the dense path (done as automated tests, not opinions): the `query:` prefix is applied; query and stored vectors have unit length; cosine distance (`<=>`, `vector_cosine_ops`) is used by every method; the live tag filter is applied;
Tamil queries run against Tamil documents and against English documents separately.

Experiments, each reported with before/after on the Tamil golden subset and adopted **only if it helps and hurts no other segment**:
Unicode normalisation (NFC vs NFKC) of both the stored text and the query; zero-width characters and Tamil-specific marks; whitespace; Tamil stop words (derived from corpus document frequency, never a hand-picked list applied blindly);
transliteration variants for names; court-name, party-name and date-format variants (variant tables built from the corpus metadata, used as extra OR terms or as soft hints);
code-mixed queries (split by script, run both halves); BM25: `simple` configuration (the baseline, known to keep Tamil words whole), `pg_trgm` fuzzy matching, exact phrase matching for case numbers, names, courts, statutes and legal phrases.
For fuzzy matching the cheap design is a **vocabulary table**: distinct terms with document frequency plus a trigram index on that small table, used to map a misspelled or variant query term to nearby real terms; indexing the full chunk text with trigrams would roughly triple storage and is only considered if this fails.
No stemming or language configuration is applied without evidence it helps Tamil.

Deliverable: a Tamil report with the token ratios, recall/precision/MRR/nDCG per method, failure cases (the questions each method missed, with the chunk the lawyer labelled), and a ranked list of improvements, each with its measured gain. Tamil support is described as good only if the numbers say so.

## 5. Reranker evaluation plan (Phase 3)

Candidates: `BAAI/bge-reranker-v2-m3` (568M) and `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (118M, pending question 6). Run on CPU through `sentence_transformers.CrossEncoder` (already installed).
A note found while planning: e5 and these rerankers share the XLM-R tokenizer, and a chunk can be up to 500 tokens, so chunk plus question can exceed the 512-token limit and get truncated; the harness
measures the truncation rate per language.

Grid: language (English, Tamil, mixed) x candidates (20, 30, 50) x batch size (4, 8, 16) x model. For each cell: nDCG@10 gain over RRF, Precision@5 gain, Recall@10 preserved, MRR gain, latency p50/p95, peak process memory,
tokenisation/truncation behaviour, behaviour on duplicate-heavy result sets, behaviour on failure (model missing, timeout, out of memory).

Integration (built only after the evaluation, behind a flag, default **off**): `Reranker` interface; reranks only after deduplication and RRF; keeps `rrf_rank`, `rerank_score`, `final_rank` on every candidate;
settings `RAG_RERANK_ENABLED`, `RAG_RERANK_MODEL`, `RAG_RERANK_TOP_N`, `RAG_RERANK_BATCH`, `RAG_RERANK_TIMEOUT_MS`, `RAG_RERANK_THREADS`; a circuit breaker; on any failure or timeout the RRF order is returned and the response is marked degraded.

**Enable rule (written down now so it cannot be bent later):** default-on only if, on at least 30 approved questions, nDCG@10 and MRR improve over RRF with the paired-bootstrap interval above zero, Recall@10 does not fall by more than 0.02, no language segment gets worse, and p95 added latency at the chosen top-N is within the budget
(proposal: 3 s). Otherwise: leave it off, or enable it only for the segments where it wins (for example English only). The report ends with that recommendation and the measured defaults.

## 6. Access-control completeness (Phase 4)

`document_acl` (migration `0012`, new table only, `document_chunks` untouched):

| Column | Meaning |
|---|---|
| `id`, `workspace_id BIGINT NOT NULL DEFAULT 1` | key; default workspace, no multi-tenant behaviour |
| `subject_type` (`role` or `user`), `subject_value` | who: a role name or a username |
| `resource_type` (`document`, `folder`, `case`), `resource_value` | what: a document id, a folder path prefix, a case number |
| `permission` (`read`), `effect` (`allow` only) | deny-by-default: no row, no access; there are no deny rows to get wrong |
| `created_by`, `updated_by`, `created_at`, `updated_at` | audit fields |
Unique on (workspace, subject, resource). Admin remains unrestricted by role. Rows are managed with an admin command (`python -m app.access.acl grant|revoke|list`), not a UI.

Policy: `AccessScope` is built from the user's rows (their own plus their role's) and applied as it is today, in SQL, to every method and to fusion; the Python check `AccessScope.allows` stays as the last guard. The existing environment JSON rules become a
bootstrap that is imported once into the table, then ignored. If a user's scope grows past a few hundred rows the same rule is expressed as an `EXISTS` join instead of parameter lists (decided by the Phase 5 benchmark).
Unauthorised and non-existent resources are indistinguishable: the same not-found answer, counts and totals that only include permitted chunks, no existence hints in errors.

Tests: an authorisation **matrix** (users and roles x document / folder / case rules x every retrieval method, fusion and the final check) proving an unauthorised chunk never appears in the SQL candidate pool, fusion output or results (context assembly is tested in its milestone);
a mutation check on the policy code; a test that the migration seeds exactly what question 1 decides; an index/plan check that ACL conditions do not stop the HNSW or GIN indexes being used.

## 7. Performance and reliability design (Phase 5)

Built as `app/rag/retrieval/` (already planned in `rag-pipeline-plan.md` section 9): per-method timeout; global deadline; one retry with jittered backoff for transient errors only; a circuit breaker per retriever (closed / open / half-open, state and reason logged and counted);
partial-result fallback with a degraded flag; query-plan validation (a plan can only name known methods, bounded top-k and variations); safe error handling (callers get a short generic message and an id, never SQL or stack text); result-size limits (top-k and content caps).
Each search connection sets `statement_timeout` so a slow query is cancelled by the database (threads cannot be killed). Connection pool: `psycopg_pool` (question 4), sized from the benchmark.
Prepared statements: psycopg prepares a statement after five uses; filters change the SQL text, so the number of distinct statements is reviewed against the benchmark and the threshold set from evidence.

**Benchmarks** (`backend/bench/`, a synthetic database of 36k rows to start, 500k later, plus the real golden questions locally): dense, BM25, both metadata-filtered variants, RRF fusion, reranker, end-to-end retrieval.
Measures: p50/p95/p99, error and timeout rates, circuit-breaker activations, index usage and rows scanned (`EXPLAIN (ANALYZE, BUFFERS)` parsed), process memory, database connections in use (`pg_stat_activity`).
A load run with 10 concurrent users (a mixed query set, thread-per-user), an index-usage validation script that fails if a plan stops using HNSW or GIN, and a memory benchmark.
Rule: every optimisation is recorded as before/after numbers in the report; ACL checks, the live-version filter and deduplication are never removed for speed.

## 8. Folder and module structure

```
backend/app/rag/eval/        golden.py (models) store.py (psycopg) labels.py (anchor resolution) runner.py metrics.py report.py compare.py review.py (xlsx) draft.py tamil.py rerank_eval.py cli.py
backend/app/rag/retrieval/   reranker.py resilience.py (timeout, retry, breaker) orchestrator.py validation.py
backend/app/access/          acl_repository.py acl_policy.py cli.py
backend/alembic/versions/    0011_eval_golden.py  0012_document_acl.py   (new tables only)
backend/bench/               latency.py load.py memory.py index_usage.py
backend/tests/rag/           mirrors the modules; synthetic fixtures only
docs/                        retrieval-evaluation.md, tamil-retrieval-report.md (generated), reranker-report.md (generated), access-control.md
```

## 9. Configuration

| Variable | Default |
|---|---|
| `EVAL_TOP_K` / `EVAL_BOOTSTRAP_SAMPLES` | 20 / 1000 |
| `EVAL_REGRESSION_DROP` / `EVAL_LATENCY_RISE` | 0.03 / 0.25 |
| `EVAL_MIN_QUESTIONS_FOR_GATE` | 100 |
| `EVAL_REPORT_DIR` | `F:\Lawyer Ai\data\eval\reports` (outside the repo) |
| `RAG_RERANK_*` | enabled=false until Phase 3 decides; model, top-N, batch, timeout, threads |
| `RAG_SEARCH_TIMEOUT_MS` / `RAG_RETRIEVAL_DEADLINE_MS` | 1200 / 2000 |
| `RAG_RETRY_MAX` / `RAG_BREAKER_*` | 1 / 5 failures in 30 s, open 20 s |
| `RAG_DB_POOL_MIN` / `RAG_DB_POOL_MAX` | set from the benchmark |
| `SEARCH_COLBERT_ENABLED` / `SEARCH_MULTIVECTOR_ENABLED` | **false** (unchanged) |
| `ACL_DEFAULT_WORKSPACE_ID` | 1 |

## 10. Test plan

Unit tests for metrics (hand-computed small cases), label resolution (a reprocessed document keeps its labels), review import (invalid status or missing reviewer rejected), report and comparison logic (a planted regression is flagged), reranker wrapper (timeout, error, breaker, fallback to RRF order),
resilience (injected slow and failing searches), ACL matrix and SQL policy, plan validation. Integration tests on a throwaway Postgres with the real migrations. A planted-bug mutation check on metrics and ACL code. The Tamil diagnostics are tested on a small invented Tamil corpus.

## 11. Implementation milestones

| Step | Content | Exit criteria |
|---|---|---|
| **R0** | M0 completes (separate) | exit criteria in `rag-pipeline-plan.md` |
| **R1** | Phase 1: migration `0011`, golden models, label resolution, metrics, runner, reports, comparison, review export/import, draft generator, CLI, CI fixture | harness runs end to end on the synthetic fixture; planted regression flagged; I deliver 15 candidate questions with proposed evidence for lawyer review |
| **R2** | Phase 2: Tamil diagnostic tool and the dense-path verification tests; experiments run once 15+ approved questions exist | Tamil report with token ratios and per-method metrics; improvements listed with measured gains |
| **R3** | Phase 3: reranker evaluation harness; both models downloaded and measured; integration behind the flag | comparison report and a written enable/disable/segment recommendation; flag off unless the rule passes (needs 30 approved questions) |
| **R4** | Phase 4: migration `0012`, ACL repository and CLI, scope from the table, matrix tests, docs | matrix green; nothing unauthorised in any candidate pool; behaviour for existing roles as decided in question 1 |
| **R5** | Phase 5: resilience layer, query-plan validation, benchmarks, pool and prepared-statement review | before/after numbers for every optimisation; load run at 10 users; index-usage script green |

Critical path is people, not code: lawyer approval of 15 questions (needed for R2 tuning and before M3 ends), then 30 (reranker default), then 100+ (release gates).

## 12. Risks

| Risk | Mitigation |
|---|---|
| Labels rot when documents are reprocessed | stable anchors (document key, pages, quote) resolved at run time; stale labels reported |
| Small golden set gives noisy numbers | n and bootstrap intervals on every number; "directional" below 100; no gates before 100 |
| Draft questions written by me bias the set | lawyers approve, correct or reject each; I never mark anything approved; synthetic fixture is for the harness only |
| Deny-by-default hides all data from existing users | question 1; seed rows or deliberate rollout; test of the seeded behaviour |
| CPU reranker too slow or too heavy on 15.6 GB | measured grid; timeout and fallback to RRF order; may stay off or run for some segments |
| Tamil fixes help one segment and hurt another | adopt only with before/after on every segment |
| Benchmark on random synthetic vectors is not real data | labelled as such; real-data numbers come from the golden questions on the live corpus |
| Pool and prepared-statement changes alter behaviour | introduced behind settings with before/after benchmarks |
