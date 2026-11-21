# RAG pipeline plan (RAG-only, for approval, no code yet)

Supersedes `rag-platform-plan.md` for scope (that file covered auth, gateway, tenancy and more; those are now out of scope).
In scope: the RAG path you listed (about 40 quality layers), built in milestones **M0-M12** (section 14). Search strategy: dense, BM25, metadata-filtered dense and
metadata-filtered BM25, then a reranker; ColBERT and multi-vector are optional and stay off unless evaluation shows they help. Out of scope: auth/JWT/email, tenancy, rate limiting, API gateway, A/B, feedback,
deployment/Kubernetes, backup, compliance certification, any UI, any new vector database, any external AI service.
Fixed choices: PostgreSQL + pgvector, psycopg repositories, multilingual-e5-base (768-d, normalised, `passage:`/`query:`),
live tag `e5-base-v1`, the existing SQL access policy, **Gemma 3 4B-it (Q4_K_M) through local Ollama**. No data leaves the PC.

## 1. What I already know (your six "please provide" items)

| Item | Answer from the repo and this PC |
|---|---|
| Repository | `Lawyer AI/`: `backend/app/{api,core,db,pipeline,search,petition,services,workers}`, `backend/alembic/versions`, `backend/tests`, `docs/`, `frontend/`. New RAG code goes in `backend/app/rag/`; `app/search/` is reused unchanged. |
| Retrieval interfaces | `dense_search(conn, vector, filters, top_k)`, `sparse_search(conn, query, filters, top_k, mode)`, `hybrid_search(...)`, `colbert_search(conn, token_vectors, filters, top_k)`, `multivector_search(conn, vector, filters, top_k, kinds)`; each returns hits `{chunk_id, document_id, document_version_id, content, metadata, start_page, end_page, section_title, paragraph_numbers, score...}`. `SearchFilters(court, case_number, document_type, language, folder, date, date_from, date_to, document_ids, version, access)` is applied inside the SQL. `ResultFusionService(repository).fuse(variations, top_k, filters, near_duplicates)` fuses lists. |
| Schema | Alembic `0001`-`0010`. Key tables: `documents`, `document_versions` (status, `indexed_at`), `document_chunks` (content, embedding, metadata JSONB with court / case_numbers / document_type / language / document_date / folder_path / has_table / id_number_flags), `document_pages`, `document_blocks`, plus the search tables from `0010`. |
| API contract | `docs/api-contract.md`; search endpoints under `/api/search/*`; HTTP Basic auth stays as is. |
| Ollama / VRAM | Ollama is installed; only `qwen2.5:7b` is pulled, **Gemma is not pulled yet**. GPU: RTX 2050, **4 GB VRAM**; RAM 15.6 GB with ~3.7 GB available while the Docker stack is stopped. |
| Test conventions | pytest inside the backend image; pure-logic tests plus DB tests against a throwaway database (`SEARCH_TEST_ADMIN_URL`); made-up data only; files under 250 lines. |

## 2. Questions that I cannot answer from the repo

1. **Chat UI contract.** Which endpoint does the existing chat UI call, what does it send (just the question, or history, or a conversation id), and does it expect SSE or WebSocket? Until I know, I will add one new endpoint (section 5) and adapt it to the UI's shape.
2. **Pull Gemma now?** `ollama pull gemma3:4b` (about 3.3 GB; the default tag is Q4_K_M, I will confirm with `ollama show`). It is a model download, no data is sent.
3. **Tokenizer.** Exact Gemma token counts need the model's `tokenizer.json` (about 30 MB) from Hugging Face. You already have gated access. OK to download only that file? Otherwise I fall back to a conservative estimate and read Ollama's real counts after each call.
4. **Streaming default.** `verified` (generate fully, verify, then stream the verified answer, nothing unchecked is ever shown, but the first words appear only after generation finishes, probably 10-30 s on this GPU, with status events meanwhile) or `live` (stream draft tokens marked unverified, then replace them)? I recommend `verified`.
5. **Prerequisite M0.** Sparse search depends on the `0010` side-table fix (the current migration locked `document_chunks` for 113 s). Do you still want that finished first, before Phase A? I recommend yes; it touches only the search layer.
6. **Golden questions timing.** Evidence thresholds (section 9) can only be calibrated with labelled questions. Can the first 15 lawyer-approved questions exist before Phase A ends? Without them thresholds ship as untuned defaults.
7. **Dev database.** Tests need only the preview Postgres container. May I start just that one, rather than the whole live stack?
8. **Reranker model.** A reranker is now required. It must run on the **CPU**: the 4 GB GPU is taken by Gemma. Candidates that sentence-transformers can load with no new dependency are
   `BAAI/bge-reranker-v2-m3` (multilingual, best quality, 568M parameters, slow on CPU) and a smaller multilingual MiniLM cross-encoder (fast, weaker on Tamil). I have not measured either on Tamil.
   Proposal: download both, run them on the golden set, keep the better one that fits the time budget. OK to download them (model files only, no data sent)?

## 3. Architecture and module boundaries

(The "Phase" tags in sections 3-12 map to the final milestones: Phase A = M3-M5, Phase B = M6-M7, Phase C = M8-M10, Phase D = M1-M2, Phase E = M11-M12. M0 comes first.)

```
question + filters + user scope
   -> QueryPipeline (understand, language, security, rewrite, expand, decompose, filters)    [Phase D]
   -> RetrievalOrchestrator (plan, concurrent searches, deadlines, breakers, fallback)        [Phase A]
   -> Fusion (existing RRF/dedupe) -> Authority -> Sufficiency -> Refinement loop             [Phase A]
   -> ContextPipeline (MMR diversity, expansion, tables, compression, token budget, builder)  [Phase B]
   -> AnswerPlanner -> PromptAssembler(versioned template) -> Generator(Ollama, streaming)     [Phase B]
   -> Verifier (citations, grounding, hallucination, contradiction, redaction, guardrails)     [Phase C]
   -> Confidence / Refusal -> RagAnswer
   cross-cutting: Cache, Trace, Metrics                                                        [Phase E]
```
Rules: one `RagOrchestrator` (application layer) calls services only through `Protocol` interfaces; adapters (Postgres repository, Ollama client,
tokenizer, Redis) are created in one composition root, `rag/container.py`; every optional step has a feature flag and a defined "off"
behaviour; deterministic logic first, Gemma only where stated and always with validated JSON; the existing ACL scope travels in `SearchFilters.access` and is
applied by SQL, so no new access code is written, only re-checked on output.

## 4. Folder structure (`backend/app/rag/`)

```
settings.py  models.py  container.py  orchestrator.py          # typed config, Pydantic models, wiring, the one entry point
query/       understanding.py language.py rewrite.py expand.py decompose.py filters.py security.py pii.py
retrieval/   plan.py orchestrator.py resilience.py (timeouts, retry, breaker) fallback.py freshness.py authority.py sufficiency.py refinement.py
context/     diversity.py expansion.py tables.py compression.py token_budget.py builder.py planner.py
prompts/     store.py assembly.py templates/<template_id>/<version>.yaml
generation/  ollama_client.py streaming.py
verify/      citations.py links.py grounding.py hallucination.py contradiction.py redaction.py guardrails.py confidence.py refusal.py
caching/     query_cache.py answer_cache.py
observability/ trace.py metrics.py
eval/        golden.py metrics.py runner.py report.py   (CLI: python -m app.rag.eval)
api/rag.py   # the router (backend/app/api/rag.py), thin
```

## 5. Database migrations and API changes (only what is strictly required)

- **Migrations.** None for Phases A-D. Phase E adds one table, `rag_traces` (request id, user name, filters, redacted trace JSONB, status, latency, created_at),
  as a new table only; **no migration touches `document_chunks`** (enforced by a test that scans new migration files). The `0010` side-table fix is M0, not part of RAG.
- **Prompts** are version-controlled YAML files (no table). **Golden data** are local files outside the repo (they quote client text). **Caches** live in Redis.
- **API.** New only, existing contracts untouched:
  - `POST /api/rag/answer` -> `RagAnswer` (non-streaming)
  - `POST /api/rag/answer/stream` -> Server-Sent Events: `status`, `token` (verified sentences), `citation`, `done` (final text, citations, confidence, trace id), `error`; cancelling the HTTP request cancels generation
  - `GET /api/rag/trace/{trace_id}` (admin) and `GET /metrics` (Prometheus text, admin) in Phase E
  - request: `{question, conversation: [{role, content}] (last N turns, optional), filters (existing FiltersIn), options: {as_of, stream_mode, max_refinements}}`
  - response: `{trace_id, status: answered|refused|needs_clarification|degraded, answer: {text, language, claims: [{text, support, citation_ids}]}, citations: [{id, chunk_id, document_id, version, pages, section, link}], confidence, extracted_filters: {applied, suggested}, refusal: {reason, next_steps}, degraded: {is_degraded, failed_components}, usage: {tokens_in, tokens_out, latency_ms}}`

## 6. Configuration (typed, validated at start-up, defaults documented; all via env)

| Group | Variables (defaults) |
|---|---|
| model | `RAG_OLLAMA_URL`, `RAG_MODEL=gemma3:4b`, `RAG_NUM_CTX=4096`, `RAG_MAX_OUTPUT_TOKENS=768` (512-1024), `RAG_TEMPERATURE=0.2` (0.1-0.3), `RAG_GENERATION_TIMEOUT_S=120`, `RAG_GENERATION_RETRIES=1` |
| retrieval | `RAG_SEARCH_PLAN` (default: dense, bm25, metadata_dense, metadata_bm25; `colbert` and `multivector` off), `RAG_RETRIEVAL_DEADLINE_MS=2000`, `RAG_SEARCH_TIMEOUT_MS=1200`, `RAG_RETRY_MAX=1`, `RAG_BREAKER_FAILURES=5`, `RAG_BREAKER_WINDOW_S=30`, `RAG_BREAKER_OPEN_S=20` |
| rerank | `RAG_RERANK_ENABLED=true`, `RAG_RERANK_MODEL` (see question 8), `RAG_RERANK_TOP_N=30`, `RAG_RERANK_BATCH=8`, `RAG_RERANK_TIMEOUT_MS=4000` (on timeout or error: keep RRF order) |
| evidence | `RAG_MIN_EVIDENCE_CHUNKS=2`, `RAG_MIN_DENSE_SIMILARITY` (calibrated), `RAG_MAX_REFINEMENTS=2` |
| authority | `RAG_AUTHORITY_ENABLED`, `RAG_AUTHORITY_WEIGHTS_JSON` (document type, court level, recency, folder reliability), `RAG_AUTHORITY_MAX_BOOST=0.25` |
| context | `RAG_MMR_LAMBDA=0.7`, `RAG_EXPANSION_MODE=neighbors|section|page|off`, `RAG_CONTEXT_MAX_CHUNKS=8`, `RAG_COMPRESSION_ENABLED` |
| query | `RAG_REWRITE_ENABLED=false`, `RAG_EXPAND_MAX_VARIATIONS=4`, `RAG_DECOMPOSE_MAX_DEPTH=2`, `RAG_TRANSLATE_QUERIES=false` |
| verify | `RAG_GROUNDING_SUPPORTED_MIN`, `RAG_HALLUCINATION_ACTION=regenerate|downgrade|refuse`, `RAG_LLM_VERIFIER_ENABLED=false` |
| security | `RAG_INJECTION_MODE=block|downgrade|log`, `RAG_QUERY_PII_MODE=mask|off`, `RAG_OUTPUT_MASK_IDS=true` |
| cache | `RAG_QUERY_CACHE_TTL_S`, `RAG_ANSWER_CACHE_ENABLED=false`, `RAG_ANSWER_CACHE_TTL_S` |
Existing `FUSION_*` and `SEARCH_*` settings stay as they are.

## 7. Domain models (Pydantic v2, frozen)

`RagRequest`, `UserScope` (username, role, `AccessScope`) · `QueryUnderstanding` (intent, language, entities, case_number, court, parties, dates, document_type, legal_domain, temporal, ambiguity) ·
`QueryPlan` (variations, sub-questions with dependencies, filters applied/suggested, search plan) · `SearchRun` (method, query_id, status, latency, hits, error) ·
`Candidate` (chunk + RRF + authority + final score) · `EvidenceVerdict` (sufficient | insufficient | conflicting | needs_clarification + reasons) ·
`ContextChunk` / `ContextBundle` (ordered, with citation tag `C1..Cn`, token counts) · `AnswerPlan` · `PromptRecord` (template id/version, hash, model, context chunk ids) ·
`GenerationResult` (raw JSON, usage, finish reason, latency, model digest) · `Claim` / `Citation` / `Verification` · `RagAnswer` · `RagTrace`.

## 8. Service interfaces (all `Protocol`s)

`QueryUnderstander`, `LanguageDetector`, `QueryRewriter`, `QueryExpander`, `QueryDecomposer`, `FilterExtractor`, `QuerySecurityChecker`, `PiiMasker`,
`Retriever` (one per search method), `RetrievalOrchestrator`, `CircuitBreaker`, `AuthorityScorer`, `SufficiencyChecker`, `ConflictDetector`, `Refiner`,
`DiversitySelector`, `ContextExpander`, `TableHandler`, `ContextCompressor`, `TokenCounter`, `ContextBuilder`, `AnswerPlanner`, `PromptStore`, `PromptAssembler`,
`Generator`, `CitationExtractor`, `CitationValidator`, `LinkBuilder`, `GroundingVerifier`, `HallucinationDetector`, `OutputRedactor`, `OutputGuardrail`,
`ConfidenceScorer`, `RefusalBuilder`, `QueryCache`, `AnswerCache`, `Tracer`, `MetricsSink`, `GoldenStore`.

## 9. Design: retrieval orchestration (Phase A)

- **Plan.** A search plan maps intent/complexity to methods and variations (up to 4 variations x 6 methods = 24 lists). Optional methods (ColBERT, multi-vector) run only
  if enabled and indexed. Every search receives the same `SearchFilters` including `access`.
- **Concurrency and deadlines.** The existing search functions are blocking psycopg calls. The orchestrator runs each in a worker thread with its own connection and waits with a
  global deadline and per-search timeout. Threads cannot be killed, so each connection also sets `statement_timeout` so the database cancels the query and the
  connection is freed. Late results after the deadline are discarded.
- **Retry.** One retry with jittered backoff for transient errors only (connection loss, deadlock); never for timeouts or bad requests.
- **Circuit breaker.** Per dependency (database searches, query embedding, ColBERT encoder, Ollama): closed, open after N failures in a window, half-open probe after a
  cool-down. State, failure reason and recovery are logged and counted.
- **Fallback.** A failed or open search is skipped; the run is marked degraded with the failed components. Fallback order is configurable (default: if dense fails, sparse +
  metadata). If every search fails, the answer is a system-unavailable refusal; the model is never called with nothing.
- **Freshness.** Already enforced (live tag + ACTIVE). "As of date": superseded versions' chunks are **deleted** when a new version activates, so true historical
  versions cannot be searched. `as_of` can only (a) exclude versions indexed after the date and (b) filter by the document date. I will state this limit in the response.
- **Authority.** Score in [0, `MAX_BOOST`] from document type (e.g. judgment/order above petition), court level (Supreme > High > District/Sub > Magistrate/Family),
  recency, and a configurable folder/source reliability map; "official vs draft" is inferred from document type and file name since no field exists. Applied as a bounded
  multiplier on the RRF score and shown per candidate (explainable); it never overrides relevance.
- **Sufficiency (deterministic).** Checks: enough chunks above the similarity/RRF thresholds; required entities from the understanding (case number, court, party, date) appear in the
  evidence text or metadata; query-term coverage; conflicts from a `ConflictDetector` (null in Phase A, real in Phase C). Output: sufficient / insufficient / conflicting / needs clarification
  (ambiguity detected). **Caveat:** e5 cosine scores sit in a narrow band (unrelated text often 0.7-0.8), so thresholds are meaningless until calibrated on the golden set.
- **Refinement.** At most 2 rounds. Deterministic refinements first (add the missing entity terms, relax soft filters, add a keyword variation); Gemma-assisted refinement only behind a flag.
  Each round (query, verdict, counts) is recorded in the trace. Still insufficient: refusal or a clarification question.

## 10. Design: context, generation, verification (Phases B-C)

- **Context.** MMR over the fused candidates (lambda configurable) with source and page/section coverage; the most authoritative, highest-ranked chunk represents a cluster. Expansion pulls
  neighbouring chunks (`chunk_index` +-1, same version and section) through the same ACL SQL, only when a chunk starts or ends mid-sentence or the section is short. Tables keep their header row
  and are never split; chunks from pages without an approved table are already excluded by ingestion. Extractive compression only when over budget: drop repeated lines and duplicate sentences,
  then lowest-scoring sentences, never altering text; numbers, dates, case numbers and party names are protected.
- **Token budget.** Count with the real Gemma tokenizer behind `TokenCounter`; reserve system + query + history + output + safety margin; trim context from the lowest-ranked chunk up;
  never exceed `RAG_NUM_CTX`; report actual tokens (also compared against Ollama's `prompt_eval_count`).
- **Prompts.** YAML templates (`id`, `version`, `language`, `task`, `system`, `output_schema`, `safety_rules`), loaded and validated at start-up, hashed; the active version is configuration.
  Assembly puts system rules first, then the question and history, then the evidence in a block wrapped by **random per-request delimiters**; document text is escaped so it cannot close the block.
  Chunks are tagged `C1..Cn` (short tags a 4B model copies reliably, mapped back to real ids).
- **Generation.** Ollama `/api/chat` with `format` set to a JSON schema (answer claims, each with `citations: ["C1"]`, or a refusal), low temperature, `num_predict`, stop conditions, timeout, one retry for
  connection errors. Records model digest, prompt hash, tokens, finish reason, latency. Output is never trusted: invalid JSON gets one repair/regenerate attempt, then refusal.
- **Streaming.** Phase B ships non-streaming first. Default streaming mode is `verified` (question 4): status events while retrieving, generating and verifying, then the verified sentences, then `done`.
  The persisted answer is exactly the text that was streamed.
- **Verification.** Citation extraction maps tags to chunks and rejects any tag not in the context; validation re-checks existence, that it was retrieved, authorised (re-run through the ACL) and live.
  Grounding: each claim is checked against its cited chunks deterministically (numbers, dates, case numbers, quoted spans, term containment, plus an e5 claim-to-chunk similarity), classified supported /
  partial / unsupported / contradictory; an optional local Gemma entailment check is flagged off by default. Hallucination: entities in the answer (case numbers, dates, amounts, party names from metadata and capitalised
  English names; Tamil names are a known weak spot) that are absent from the context are flagged; high risk means regenerate once, then downgrade or refuse. Contradictions: compare dates, case numbers and
  outcome words (allowed/dismissed/granted/rejected) across chunks of the same case; disclose both sources, prefer the more authoritative/current one by policy, never silently pick.
- **Redaction and guardrails.** The existing policy only decides which chunks a user may see, so output redaction means: nothing from unauthorised chunks, and Aadhaar/PAN-like numbers (chunk flag + pattern) masked for non-admin
  users. Guardrails: no fabricated citations, no legal conclusion without a cited basis, a "this is information from the documents, not legal advice" line, unsafe-request refusal.
- **Confidence and refusal.** Rule-based score from retrieval strength, authority, number of supporting sources, citation validity, grounding share, contradiction status and evidence coverage ->
  high / medium / low / insufficient (documented as "support for the answer", never legal certainty). Refusals are templated per language with next steps (add a case number or court, narrow the date range).
- **Security.** User query and document text are both untrusted: pattern and heuristic injection detection in English and Tamil, document delimiters as above, instructions never taken from evidence,
  a flagged chunk is excluded or downgraded. Sensitive data in the query is masked before it reaches logs and traces. These two checks ship with Phase B (a minimal version) because they must exist before the first generation.

## 11. Design: query understanding (Phase D)

Deterministic first: language by script ratio (Tamil/English/mixed/unknown) reusing the chunk language logic; case numbers, courts, dates, document types, statutes and parties through the existing parsers in
`pipeline/case_metadata.py` and controlled vocabularies built from the live corpus metadata (courts, document types); intent by rules with Gemma fallback. Extracted filters are returned as
`applied` (certain, validated against vocabularies) or `suggested` (uncertain, used only as a ranking hint or confirmed with the user), never silently applied. Rewriting resolves follow-ups from the last N
turns, off by default, and never adds a case number, party or date that is not in the history or question. Expansion creates up to 4 variations (keyword, semantic, legal-term, Tamil/English) only for
vague or complex queries. Decomposition only for multi-part questions, depth <= 2, with dependencies; later sub-queries may use earlier results; hard iteration limit. Translation stays off.

## 12. Caching, tracing, metrics, evaluation (Phase E)

- **Cache.** Redis. Query cache stores fused retrieval for (normalised query, filters, scope hash, embedding/model/prompt versions); answer cache stores final answers only for answered, high/medium
  confidence, non-degraded results. Keys include a hash of the user's access scope; a user whose scope differs never shares an entry. Invalidation without changing ingestion: each key embeds a **corpus
  fingerprint** (count of ACTIVE versions, latest `indexed_at`, highest active version id) read in one fast query, so any activation or deletion changes the key. Redis down: skip the cache. Hit/miss metrics.
- **Trace.** One `RagTrace` per request with the trace id: understanding, plan, searches (latency, counts, errors), dedupe decisions, RRF and authority scores, context ids, prompt hash/version, model metadata,
  citations, verification, confidence, latency, errors. Query and answer text are masked in stored traces by default; chunk ids and hashes are kept. Stored in `rag_traces`.
- **Metrics.** `prometheus_client` registry, `/metrics`: retrieval latency per method, cache hits/misses, Gemma latency, tokens in/out, refusals, citation failures, grounding failures, errors, breaker state.
- **Evaluation.** `python -m app.rag.eval`. Golden items (question, language, expected answer summary, required chunks/pages, required entities, acceptable refusal condition, difficulty, status `draft|approved|rejected`,
  reviewer, date) live **outside the repo** (client text). I draft candidates with the chunks I propose as evidence; **only items a lawyer marks approved are used**; the model never labels anything by itself.
  Target 30 approved (15 English factual, 15 Tamil factual, 10 mixed/follow-up/clarification), 50 preferred. Metrics: recall@k, precision@k, MRR, nDCG, citation precision and coverage, groundedness,
  answer correctness, hallucination rate, refusal correctness, latency. Reports are Markdown with a diff against the last accepted baseline; a gate script runs when chunking, embeddings, retrieval,
  reranker, prompt templates or the model change.

## 13. Test plan

Unit tests for every module (pure logic, injected fakes). Integration tests on a throwaway Postgres (the existing pattern). Generation tests use a **fake Ollama HTTP server** (valid JSON, invalid JSON, slow, 500s,
truncated streams, fabricated citations); a small set of live-Ollama smoke tests are marked and skipped by default. Adversarial corpora: prompt injection in queries and in chunks (English and Tamil), fake citation tags, ACL bypass
attempts (a chunk the user may not see must never reach context, citation or cache), stale-version leakage, breaker and timeout behaviour with injected slow/failing searches, determinism of the whole pipeline for the same input.
Mutation spot-checks on verification and access code (as done for fusion). A migration-safety test forbids any new migration altering `document_chunks`.

## 14. Milestones M0-M12 (approved order) and measurable targets

Retrieval strategy: **four searches first** (dense, BM25, metadata-filtered dense, metadata-filtered BM25) with up to 4 query variations, fused by RRF, then a **reranker**.
ColBERT and multi-vector stay built but **off**; they are turned on only if the evaluation shows they improve recall@10 or precision on the golden set.

| M | Scope (your path) | Exit criteria |
|---|---|---|
| **M0** | Stabilise retrieval: `0010` side-table fix (no lock on `document_chunks`), dense uses the HNSW index (measured with EXPLAIN), six methods + fusion + dedupe tests pass on Docker Postgres, mutation check completed, before/after latency recorded | migration lock under a few seconds on 36k rows; all search/fusion tests green |
| **M1** | Input validation, query security (prompt-injection), query PII masking, language detection, query understanding | injection corpus (EN + TA) blocked or downgraded; Tamil/English/mixed detection tests; understanding object stored in the trace |
| **M2** | Query rewriting (flagged, off by default until measured), multi-query generation (max 4), decomposition, filter extraction (applied vs suggested) | no invented entities (tested); variation count never exceeds the setting; every variation carries the same ACL filters |
| **M3** | Retrieval orchestration: four-search plan, global and per-search deadlines, `statement_timeout`, retry, circuit breakers, partial-result fallback | injected slow/failing searches give degraded results; all-fail gives a refusal and Gemma is never called |
| **M4** | Fusion (existing RRF, dedupe) + **reranker** + freshness/as-of + source authority | reranker failure falls back to RRF order; authority bounded and explained; rerank measured on CPU |
| **M5** | Evidence sufficiency check + refinement loop (max 2) + MMR diversity | verdicts (sufficient / insufficient / conflicting / needs clarification) tested; loop never exceeds 2 rounds |
| **M6** | Page/section expansion, table-aware selection, extractive compression, token budget (Gemma tokenizer), context builder, answer plan | context never exceeds the 4096-token budget; tables never split; numbers/dates/case numbers survive compression |
| **M7** | Versioned prompts, Gemma 3 4B-it generation through Ollama (strict JSON), streaming | valid cited JSON in tests (fake and live Ollama); stream equals persisted answer; **tokens/second measured on this GPU** |
| **M8** | Citation extraction, citation validation, source links | no citation outside the context ever returned; links respect the ACL |
| **M9** | Grounding verification, hallucination detection, contradiction detection, output redaction | unsupported/invented facts flagged; conflicts disclosed; Aadhaar/PAN masked for non-admin |
| **M10** | Confidence score, refusal handling, output guardrails | refusal templates (EN/TA) with next steps; guardrail tests; no answer without support |
| **M11** | Query cache, answer cache, tracing (`rag_traces`), Prometheus metrics | cache never crosses access scopes (tested); traces redacted; `/metrics` scrapes |
| **M12** | Offline evaluation with the lawyer-approved golden set; first baseline; decision on ColBERT/multi-vector | report produced; targets below compared; baseline stored |

Generation defaults: context window **4096 tokens**, temperature 0.1-0.3 (default 0.2), max output 512-1024 tokens (default 768), strict JSON, citation required, refusal required when evidence is weak.
Token budget inside 4096: system rules ~350, question and history ~150, output reserve 768, safety margin ~100, leaving **about 2,700 tokens for evidence**.

### Evaluation targets (set now, adjustable only after the first evaluation run)

| Metric | Target |
|---|---|
| Retrieval recall@10 | >= 0.85 |
| Citation precision | >= 0.95 |
| Grounded-answer rate | >= 0.90 |
| Hallucination rate | <= 2% |
| Refusal correctness | >= 0.90 |
| P95 end-to-end latency | <= 15 s |

Two honest limits on these targets: (1) with 30-50 approved questions, a 2% hallucination rate is one question out of fifty, so the number is a signal and not a proof until the golden set grows;
(2) the 15 s latency target depends on how fast Gemma 4B generates on this GPU, which is measured in M7 before the target is treated as binding.

## 15. Risks

| Risk | Mitigation |
|---|---|
| **4 GB VRAM**: a 4B Q4 model uses ~3.3 GB, leaving little for the KV cache; long prompts spill to CPU and slow down | `num_ctx` 4096 as you specified; measure tokens/second and memory in M7 before treating the latency target as binding |
| **Tamil text in a 4096-token window**: Gemma's tokenizer splits Tamil into many more tokens than English, so a 450-token (e5) Tamil chunk may need 800-1,500 Gemma tokens and only 2-3 chunks fit | token budget uses the real tokenizer; compression and smaller expansion for Tamil; measure the real ratio on the first Tamil chunks before fixing chunk counts |
| **Reranker speed on CPU**: a multilingual cross-encoder scoring 30 chunks of ~450 tokens can take several seconds on this i5 | `RAG_RERANK_TOP_N=30`, timeout with fallback to RRF order, model chosen by measured quality and latency (question 8) |
| **15 s P95 target vs Gemma 4B speed on this GPU**: 768 output tokens at ~15-25 tokens/s is already 30-50 s | measure in M7; if the target cannot be met, reduce max output (JSON with short claims), or adjust the target after the first evaluation as you allowed |
| **Small golden set**: 30-50 questions cannot prove a 2% hallucination rate | treat targets as signals until the set grows; report confidence intervals |
| Gemma 4B follows JSON schemas and citation rules imperfectly | Ollama schema-constrained output, short citation tags, validation, one regenerate, then refusal; never trusted |
| Tamil quality of the 4B model and of e5 is unknown | Tamil golden questions are required before enabling features by default |
| e5 score compression makes thresholds hard | calibrate on golden set; ship conservative defaults and say they are untuned |
| `as_of` is limited (old versions are deleted) | stated in responses and docs |
| RAM: Ollama + Docker + embedding model on 15.6 GB | start only needed containers; measure; the plan assumes the live stack and Ollama can coexist, which I will verify |
| Retrieval threads cannot be cancelled | `statement_timeout` on each search connection |
| Prompt injection through ingested documents | delimiters, escaping, flagged chunks excluded, answers verified against evidence |
| No labelled data | lawyer-approved golden set (question 6); candidates drafted by me, never self-approved |
| Verification is deterministic and can be too strict or too loose | tune on the golden set; every rule is configurable and logged |
