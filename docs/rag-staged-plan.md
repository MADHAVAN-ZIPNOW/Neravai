# Staged RAG plan: finish retrieval, add the Gemma generation foundation (for approval, no code yet)

This plan **reconciles** your latest scope with `rag-pipeline-plan.md` (the M0-M12 design), `retrieval-quality-plan.md` (evaluation, Tamil, reranker, ACL, performance) and
`retrieval-evaluation.md` (what is built). It does not repeat their detail; it states what is new, what changes, the interfaces that keep later layers pluggable, and the order.
Fixed: PostgreSQL + pgvector + psycopg repositories, e5-base (768-d, `query:`/`passage:`), live tag `e5-base-v1`, the existing SQL allow-list access, existing live-version filter,
existing fusion (normalise, group, dedupe, RRF), existing evaluation foundation, **Gemma 3 4B-it Q4_K_M through Ollama (`gemma3:4b-it-q4_K_M`, context 4096)**. No external AI service. No 12B.
Excluded: auth, tenancy behaviour, rate limiting, gateway, A/B, feedback capture, deployment, backup, frontend, new vector database.

## 1. Your eight "please provide" items

| # | Item | Answer |
|---|---|---|
| 1 | Repository | `backend/app/{api,core,db,pipeline,search,petition,rag,services,workers}`; `app/search/` (retrieval, fusion, access) and `app/rag/eval/` (evaluation) exist; new code goes in `app/rag/` (section 4). |
| 2 | Retrieval interfaces | `dense_search`, `sparse_search`, `hybrid_search`, `colbert_search`, `multivector_search` over `SearchFilters(..., access)`; `ResultFusionService.fuse(...)`; `AccessScope` (folders, case numbers, document ids) in SQL; `PostgresBackend` (eval) wraps them. |
| 3 | Schema | Alembic `0001`-`0011`: ingestion tables, `0010` search side tables (`document_chunk_search`, ColBERT, multi-vector), `0011` golden questions, labels, runs. `document_chunks` is never altered (a test enforces it). |
| 4 | API contract | `docs/api-contract.md`; search under `/api/search/*` (dense, sparse, hybrid, colbert, multivector, results/fuse); HTTP Basic auth. |
| 5 | **Chat UI contract** | The only chat in the frontend is the **petition-drafting assistant**: `GET/POST /api/chats`, `GET /api/chats/{id}`, `POST /api/chats/{id}/messages` (body `{content}`, plain JSON reply `{assistant_message, case}`), `DELETE /api/chats/{id}/messages`, `POST /api/chats/{id}/attachment-text`, `GET /api/ai/status`. It is **not streaming** (no SSE, no WebSocket; `event-stream.ts` only serves the ingestion dashboard's `/api/events`) and it has no question-answering over case documents. There is no existing UI that expects a RAG answer or citations (question 1). |
| 6 | Ollama / VRAM | Ollama installed with only `qwen2.5:7b` (used by the petition assistant through `petition/services/ollama_client.py`). **Gemma is not pulled yet.** RTX 2050, **4 GB VRAM**, 15.6 GB RAM. |
| 7 | Test conventions | pytest in the backend image; pure-logic tests; DB tests on a throwaway Postgres (`SEARCH_TEST_ADMIN_URL`); invented data only; mutation spot-checks on security-critical code; files under 250 lines; a migration-safety test. 893 tests pass. |
| 8 | Golden questions | **None approved.** Tables, review workflow and CLI exist; no questions, so no real quality number exists. Drafting candidates needs the live Postgres, which you have not approved starting yet. |

## 2. Questions I cannot answer from the repo

1. **Where do RAG answers appear?** The existing chat is the petition assistant, which answers from a drafting template, not from case documents. Choose one: (a) a **new endpoint** that a UI you build later will call (I define the JSON and SSE contract, documented in `api-contract.md`); (b) reuse the assistant chat (`POST /api/chats/{id}/messages`), which would mix two different jobs in one conversation and change its response shape. I recommend (a); the plan assumes (a). Because the existing chat has no streaming, verified streaming is a **new** SSE endpoint, and a plain JSON endpoint comes first.
2. **Source links.** What URL does a user open to see a document at a page? The API already has `/api/documents/{id}/viewer`, `/file` and `/pages/{n}/text` (login required). I propose links like `/api/documents/{id}/viewer?version={v}&page={p}&chunk={c}` (resolvable only with access); a UI can map them later.
3. **Pull Gemma now.** `ollama pull gemma3:4b-it-q4_K_M` (about 3.3 GB). You approved pulling Gemma earlier as `gemma3:4b`; I will use the exact tag you now name. The tokenizer download (only `tokenizer.json`) and the two reranker downloads were also approved and are still pending, scheduled in sections 8 and 11.
4. **Golden data timeline.** May I start only the live Postgres container to draft candidates and collect Tamil statistics (aggregates only), and who are the reviewers? Targets stay 15 (before the query pipeline is finished), 30 (reranker), 100 (gates).
5. **Generation evaluation needs one schema addition.** "Answer correctness" cannot be measured from an `expected_answer_summary` alone. I propose a field `expected_facts` (a short list of facts the answer must contain, written by the lawyer) via migration `0013`; correctness is then the share of expected facts present and cited, a stated proxy. OK?
6. **ACL table.** The `document_acl` phase you approved earlier is not in this scope. Keep it scheduled after Phase D (the new code only ever uses `AccessScope`, so the source of the rules can change without touching RAG), or drop it?
7. **Test window for reranker timing** (approved): which day/time can Docker and Ollama be stopped for clean CPU numbers?

## 3. Architecture and module boundaries

A single orchestrator runs an ordered list of **stages** over one typed `RagContext` object. A stage is a small class (`name`, `enabled(settings)`, `run(ctx) -> ctx`, always timed and traced). Every stage depends only on interfaces,
and every optional stage has a feature flag and a defined "off" behaviour. This is the extension mechanism for everything you listed as "later":

| Later layer | Plugs in as |
|---|---|
| Advanced answer planning | a stage between context building and prompt assembly (the plan object already exists in `RagContext`, filled by a simple rule-based planner now) |
| Advanced prompt versioning / A-B | templates are loaded by id and version through `PromptStore`; a `variant` field in `RagContext` (unused now) selects a version; no assignment logic is built |
| Feedback capture | every response carries `trace_id`; feedback will reference it; nothing stored now |
| Advanced ColBERT / multi-vector | additional `Retriever` implementations in the retriever registry (they exist, flag off) |
| Advanced table extraction | a `ContextTransformer` registered in the context pipeline |
| Advanced legal reasoning / compliance | additional stages after verification, or `OutputPolicy` rules |
| Advanced verification | more `Verifier` implementations in the verification chain |

```
RagRequest -> [validate, security, language, understanding, rewrite, expand, decompose, filters]         Phase B
           -> [retrieve (plan, concurrent, deadlines, breakers, fallback)] -> [fuse: existing dedupe+RRF] -> [rerank?] -> [authority] -> [near-dup, diversity]   Phase A
           -> [sufficiency -> refine (max 2) -> retrieve again]                                              Phase A
           -> [expand, tables, compress, token budget, build context] -> [answer plan] -> [prompt] -> [generate]   Phase C
           -> [citations, grounding, hallucination, contradiction, redaction, guardrails, confidence, refusal] -> RagAnswer   Phase D
           cross-cutting: cache, trace, metrics                                                              Phase E
```
Retrieval runs before query understanding in your phase order, so Phase A uses a **trivial planner** (the original question plus the caller's filters, the four searches); Phase B later replaces the planner without touching the orchestrator.

## 4. Folder structure (`backend/app/rag/`)

```
models.py settings.py container.py pipeline.py (stage runner) orchestrator.py
query/       validation.py security.py delimiters.py language.py understanding.py rewrite.py expand.py decompose.py filters.py pii.py
retrieval/   plan.py orchestrator.py resilience.py (timeout, retry, breaker) fallback.py freshness.py authority.py reranker.py sufficiency.py refinement.py diversity.py
context/     expansion.py tables.py compression.py token_budget.py builder.py planner.py
prompts/     store.py assembly.py templates/<id>/<version>.yaml
generation/  interface.py (GenerationService) ollama_gemma.py streaming.py
verify/      citations.py links.py grounding.py hallucination.py contradiction.py redaction.py guardrails.py confidence.py refusal.py
caching/     query_cache.py answer_cache.py
observability/ trace.py metrics.py
eval/        (exists) + generation_metrics.py
backend/app/api/rag.py (thin router)
```

## 5. What each area needs that is new

**Phase A (retrieval).**
- Orchestrator runs the four searches concurrently, each in a worker thread with its own connection and `statement_timeout`; global deadline 2000 ms, per-search 1200 ms, one jittered retry for transient errors, a circuit breaker per dependency, partial results, a `degraded` flag; all-fail gives a system-unavailable answer and never calls Gemma. ColBERT and multi-vector are registered but off.
- Query embedding: cache key = (embedding model, model version, prefix `query: `, cleaned text); the vector is verified unit-length (renormalised if within tolerance, rejected otherwise); a start-up and per-run check that live chunks were embedded with the configured model, so incompatible vectors are never mixed.
- Freshness: live + ACTIVE stays. "As of date": superseded versions' chunks are deleted when a new version activates, so a historical version cannot be searched; `as_of` can only exclude versions indexed after the date and filter by document date. The response says so.
- Authority: bounded multiplier (max +25%) from document type, court level, order vs draft (inferred from document type and name), recency and a source-reliability map; shown per candidate.
- Reranker: interface, CPU, flag **off**; the evaluation and enable rule are in `retrieval-quality-plan.md` section 5 (both candidates, 20/30/50 candidates, English/Tamil/mixed, truncation rate); the enable rule needs 30 approved questions.
- Sufficiency: deterministic checks (chunk count above the calibrated thresholds, required entities present, coverage); `ConflictDetector` hook (real detector in Phase D). Refinement: max 2 rounds, deterministic first.
- Diversity: MMR with source and page/section coverage; the most authoritative, highest-ranked chunk represents a cluster.
- Thresholds on e5 scores are untuned until golden questions exist and ship marked as such.

**Phase B (query).** Deterministic first (language by script share, case numbers, courts, dates, statutes, parties, judge, document type, legal domain, temporal words, ambiguity); Gemma only for hard intent or rewriting, behind flags,
always strict JSON checked by rules; rewriting never adds a case number, party or date absent from the question and history; up to 4 variations only for vague or complex questions, all with the same access scope; decomposition depth <= 2.
Prompt-injection and PII masking: pattern and heuristic detection (English and Tamil), per-request random delimiters around untrusted text (a pure `delimiters.py` used by prompt assembly), block or downgrade, logs hold hashes, signals and counts only.
Extracted filters are `applied` (validated against vocabularies built from corpus metadata) or `suggested` (soft hint), never silently applied.

**Phase C (context and generation).**
- Context: expansion to neighbouring chunks (`chunk_index` +-1, same version and section) through the same ACL SQL, only when a chunk is cut mid-sentence or the section is short; tables kept whole with header rows (ingestion already excludes uncertain tables, so "flagged" means pages with `table_status` not OK are reported, not used); extractive compression only over budget, protecting numbers, dates, case numbers and party names.
- Token budget with the **real Gemma tokenizer** (`tokenizer.json`, offline) behind `TokenCounter`: 4096 total = system ~350 + question and history ~150 + output reserve 768 + margin ~100, leaving about **2,700 tokens of evidence**. Chunk counts are dynamic, never fixed; measured per language first (your earlier decision).
- Prompts: YAML templates (`id`, `version`, `language`, `task`, `system`, `output_schema`, `safety_rules`) loaded and hashed at start-up. Assembly: system rules, then question and history, then evidence in a block wrapped by random delimiters with escaped content; evidence tagged `C1..Cn`. Stored per request: prompt hash, template id and version, model digest, context chunk ids.
- Generation (`GenerationService` interface, `OllamaGemmaService` adapter, no Gemma in business logic): Ollama `/api/chat` with a JSON-schema `format`, temperature 0.2, `num_predict` 768, `num_ctx` 4096, stop conditions, timeout, one retry on connection errors, captured model digest, tokens, finish reason and latency. Output schema: `{answer: [{claim, citations: ["C1"]}], refusal: {reason}|null, language}`.
- Streaming: **verified** by default. Non-streaming JSON endpoint first (`POST /api/rag/answer`), then SSE `POST /api/rag/answer/stream` with `status`, `token` (verified sentences), `citation`, `done` (final text, citations, confidence, trace id), `error`; cancelling the request cancels the Ollama call; the persisted answer equals the streamed text. Latency is bounded by Gemma speed on this GPU (to be measured).

**Phase D (verification, basic).** Citation extraction maps tags to chunks and rejects any tag not in the supplied context; validation re-checks that the chunk exists, was retrieved, passes the user's access scope and is live. Source links as in question 2, only for authorised chunks.
Grounding is deterministic first (numbers, dates, case numbers, quoted spans, term containment, plus an e5 claim-to-chunk similarity), classifying supported / partially supported / unsupported / contradictory; unsupported claims are removed or flagged.
Hallucination: entities in the answer absent from the context (case numbers, dates, amounts, party names; Tamil names are a known weak spot); high risk means one regenerate, then downgrade or refuse. Contradiction: compare dates, case numbers and outcome words across chunks of the same case, disclose both, prefer the more authoritative or current source by policy, never silently pick.
Redaction: the existing policy only controls which chunks a user may see, so output redaction means nothing from unauthorised chunks and Aadhaar/PAN-like numbers masked for non-admin users. Guardrails: no fabricated citations, no legal conclusion without a cited basis, an "information from the documents, not legal advice" line, refusals with next steps in the user's language.
Confidence: rule-based from retrieval strength, authority, supporting sources, citation validity, grounding share, contradiction status and coverage, reported as high / medium / low / insufficient ("support for the answer", not legal certainty). The local-model verifier stays off.

**Phase E (cache, trace, metrics, evaluation).**
- Caches in Redis: query cache (retrieval results) and answer cache (only answered, non-degraded, high/medium confidence). Keys include the normalised query, filters, a hash of the user's `AccessScope`, embedding tag, Gemma digest, prompt version and a **corpus fingerprint** (count of ACTIVE versions, latest `indexed_at`, highest active version id) so any ingestion change invalidates entries without touching ingestion; Redis down means no cache. Hit/miss counters.
- Trace: one `RagTrace` per request (stages, plan, searches, dedupe decisions, scores, context ids, prompt hash, model metadata, citations, verification, confidence, latency, errors), stored in a new table `rag_traces` (migration `0014`, new table only), with query and answer text masked by default.
- Metrics: `prometheus_client` registry at `GET /metrics` (admin): retrieval latency per method, cache hits, reranker and Gemma latency, tokens, refusals, citation and grounding failures, errors, breaker state.
- Evaluation extension: the retrieval metrics stay; generation metrics are added to the runner: **citation precision** (cited chunks that are labelled relevant / cited chunks), **citation coverage** (labelled relevant chunks or required pages that are cited), **groundedness** (share of claims classed supported; note it uses the same verifier as the pipeline, so a lawyer spot-checks a sample), **hallucination rate** (answers with an unsupported material fact), **refusal correctness** (refused when `acceptable_refusal`, answered otherwise), **answer correctness** (share of `expected_facts` present and cited, a proxy), latency and token usage. Same rules: approved questions only, sample size and intervals, "Directional" below 100, regression comparison.

## 6. Configuration (typed, validated at start-up; all via env, `RAG_` prefix)

model `RAG_OLLAMA_URL`, `RAG_MODEL=gemma3:4b-it-q4_K_M`, `RAG_NUM_CTX=4096`, `RAG_TEMPERATURE=0.2`, `RAG_MAX_OUTPUT_TOKENS=768`, timeout, retries · retrieval plan, deadlines, retry, breaker, `RAG_SEARCH_PLAN` (dense, bm25, metadata_dense, metadata_bm25) ·
rerank flag (off), model, top-N, batch, timeout · evidence thresholds, `RAG_MAX_REFINEMENTS=2` · authority weights, max boost · context mode, MMR lambda, compression flag · query flags (rewrite off, max variations 4, decomposition depth 2) ·
security `RAG_INJECTION_MODE`, `RAG_QUERY_PII_MODE`, `RAG_OUTPUT_MASK_IDS` · verify thresholds, hallucination action · cache TTLs and flags · `RAG_STREAM_MODE=verified`. Existing `FUSION_*`, `SEARCH_*`, `EVAL_*` unchanged. ColBERT and multi-vector flags stay false.

## 7. Domain models and interfaces

Pydantic v2, frozen: `RagRequest`, `RagContext`, `QueryAnalysis` (language, intent, entities, filters applied/suggested, ambiguity), `QueryPlan`, `SearchRun`, `Candidate` (chunk + RRF + authority + rerank + final rank), `EvidenceVerdict`, `ContextBundle`, `AnswerPlan`, `PromptRecord`, `GenerationResult`, `Claim`, `Citation`, `Verification`, `RagAnswer`, `RagTrace`.
Protocols: `Stage`, `Retriever`, `QuerySecurityChecker`, `LanguageDetector`, `QueryUnderstander`, `QueryRewriter`, `QueryExpander`, `QueryDecomposer`, `FilterExtractor`, `Reranker`, `AuthorityScorer`, `SufficiencyChecker`, `ConflictDetector`, `Refiner`, `DiversitySelector`, `ContextTransformer`, `TokenCounter`, `PromptStore`, `GenerationService`,
`Verifier`, `OutputPolicy`, `ConfidenceScorer`, `QueryCache`, `AnswerCache`, `Tracer`, `MetricsSink`. One composition root (`container.py`) wires adapters; tests wire fakes.

## 8. Database and API changes (only what is required)

Migrations (new tables or columns on new tables only): `0013` adds `expected_facts` to `eval_questions` (question 5) · `0014` adds `rag_traces` (Phase E). `0012` (`document_acl`) is deferred (question 6).
API (new, nothing existing changes): `POST /api/rag/answer`, `POST /api/rag/answer/stream`, `GET /api/rag/trace/{id}` (admin), `GET /metrics` (admin). Request `{question, history[], filters, options{as_of, stream}}`; response `{trace_id, status (answered|refused|needs_clarification|degraded), answer{text, language, claims[]}, citations[], confidence, extracted_filters{applied, suggested}, refusal{reason, next_steps}, degraded{...}, usage{...}}`. Documented in `api-contract.md` before it is built.

## 9. Test plan

Unit tests for every stage with injected fakes; DB tests on the throwaway Postgres; **a fake Ollama HTTP server** for generation (valid JSON, invalid JSON, slow, 500, truncated stream, fabricated citation tags, prompt-injection text inside "evidence") so CI never needs a model; a few `@ollama` smoke tests skipped by default; adversarial corpora (injection in query and in chunks, English and Tamil; ACL bypass: an unauthorised chunk must never reach context, citation, link, cache or trace; stale-version leakage; cache keys that differ by scope); fault injection (slow and failing searches, breaker opening and recovering, reranker failure falls back to RRF order); determinism of the whole pipeline for the same input; mutation spot-checks on security, access, citation and verification code.

## 10. Phases, milestones and exit criteria

| Phase | Content | Exit criteria |
|---|---|---|
| **A** | stage runner, retrieval orchestrator, timeouts, retry, breakers, fallback, query-embedding hardening, freshness/as-of, authority, reranker interface (off), sufficiency, refinement, diversity | injected failures give partial or degraded results, all-fail gives a refusal and no model call; embedding cache and model checks tested; refinement stops at 2; telemetry emitted |
| **B** | validation, security, delimiters, PII masking, language, understanding, rewrite, expansion, decomposition, filter extraction | injection corpus (EN and TA) blocked or downgraded; no invented entities; no uncertain filter applied silently; variations capped; every variation carries the same scope |
| **C** | expansion, tables, compression, token budget (real tokenizer), context builder, answer plan, prompt store and assembly, Gemma adapter, JSON endpoint, then SSE | tokens never exceed 4096; prompts reproducible by hash; valid cited JSON with the fake and the live model; tokens per second measured on this GPU; Tamil tokens-per-chunk ratio measured; stream equals persisted answer |
| **D** | citations, links, grounding, hallucination, contradiction, redaction, guardrails, confidence, refusal | no citation outside the context or the user's scope ever returned; unsupported claims removed or flagged; conflicts disclosed; refusal tests |
| **E** | caches, tracing, metrics, generation evaluation | cache never crosses scopes; traces masked; `/metrics` scrapes; generation metrics in reports; first baseline once 15+ approved questions exist |
Reranker evaluation (both models, CPU, clean window) and the Tamil diagnostics run alongside, as in `retrieval-quality-plan.md`; the reranker stays off until its enable rule passes.

## 11. Risks (new or changed)

| Risk | Mitigation |
|---|---|
| No existing UI consumes RAG answers | question 1; the contract is documented first; the JSON endpoint ships before SSE |
| Gemma 4B on 4 GB VRAM: speed, JSON validity, Tamil quality unknown | measure first (tokens/s, JSON-valid rate, Tamil answers); schema-constrained output; one regenerate then refuse; the "verified" mode means no unchecked text is ever shown |
| 4096 tokens leaves about 2,700 for evidence, fewer chunks for Tamil | dynamic selection from the real tokenizer; compression and smaller expansion for Tamil |
| Groundedness measured by the pipeline's own verifier is circular | lawyer spot-check sample; report both numbers |
| Answer correctness is only a proxy | `expected_facts` written by lawyers; stated in every report |
| No approved golden questions yet | thresholds and defaults ship marked untuned; nothing is called a result until reviewed questions exist |
| Memory: Postgres, Redis, API with e5, Ollama with Gemma, a CPU reranker on 15.6 GB | measure; reranker off by default; start only needed containers |
