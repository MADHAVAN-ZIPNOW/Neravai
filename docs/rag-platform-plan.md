# Legal RAG platform: implementation plan (SUPERSEDED by rag-pipeline-plan.md, kept for reference)

Status: **draft for approval**. Branch `feature/parallel-retrieval`. The generation model (Gemma) is out of scope for now: it sits behind one
interface and you will set it up. Everything else in the 59 layers is planned below.

## 1. Assumptions (correct any that are wrong)

| Topic | Assumption used in this plan |
|---|---|
| Tenancy | One law firm = one workspace today, but every table carries `workspace_id` so more can be added without a rewrite. |
| Users | 5-20 people, at most ~10 asking questions at the same time. Corpus 36,000 chunks now, up to ~500,000 within a year. |
| Hardware | One Windows PC (15.6 GB RAM, 4 GB VRAM) running Docker Compose behind ngrok. A bigger server is possible later, so nothing assumes this PC. |
| Auth | Build proper token auth (layer 3). Email (verification, reset) needs an SMTP sender: layer 3 email features stay disabled until one is given. |
| Compliance | India DPDP Act applies; audit records are append-only; no client text in logs; retention is configurable per workspace. |
| Model | Generation and reranking sit behind interfaces. Their URL, name and key come from `.env`. Real client text is only sent to a model you have approved for it (see section 14). |
| Data access code | New code uses psycopg repositories like ingestion and search do (not SQLAlchemy), and Alembic for schema. |
| Languages | English, Tamil, and mixed. Nothing is translated unless configured and evaluated. |

## 2. Current state, and what is already built

Measured on this repo: FastAPI + psycopg + Alembic `0001`-`0010`; Postgres 16 + pgvector 0.8.7; Redis; RabbitMQ; auth is HTTP Basic with
users from environment variables (no tokens, no tenants, no document owners); `users` table exists but is unused by the API.

| Layers | What exists on this branch |
|---|---|
| 18 query embedding | built (`search/query_embedder.py`, `query:` prefix, normalised, cached in memory) |
| 21 six searches | built: dense, sparse (full-text), metadata filters inside the SQL, hybrid, ColBERT, multi-vector |
| 19 / 5 access | partly built: allow-list by folder, case number, document id, enforced in SQL (`search/access.py`). Needs tenants and a document ACL table. |
| 24-27 normalise, group, dedupe, RRF | built (`search/result_fusion/`), 73 tests, mutation-checked |
| 29 live version | built (live tag + ACTIVE version). "As of date" is not built. |
| 6 validation | built for search requests |

Known problems to fix first (Milestone 0): migration `0010` took **113 s** and locked `document_chunks` on 36k rows (generated column rewrites
the table and its HNSW index); dense search ignored the HNSW index because of an extra sort key (fixed, not yet re-measured); the sixth
mutation check was cut off.

## 3. Architecture

Layers, top to bottom: **API** (FastAPI routers, schemas, no logic) -> **application** (`RagOrchestrator`, use-cases) -> **domain services**
(one per capability, pure where possible) -> **infrastructure adapters** (Postgres, Redis, model clients, tokenizer) -> **database**.
Rules: routers call only application services; domain services depend on interfaces (`typing.Protocol`), never on adapters; adapters are
chosen in one composition root (`app/rag/container.py`) so any of them can be replaced or mocked; every optional capability has a feature flag
and a safe "off" behaviour.

```mermaid
sequenceDiagram
    participant C as Chat UI
    participant G as Gateway (ids, rate limit, auth)
    participant O as RagOrchestrator
    participant Q as Query pipeline
    participant R as Retrieval orchestrator
    participant F as Fusion + rerank
    participant X as Context + prompt
    participant M as Generation (model)
    participant V as Verification
    C->>G: POST /api/v1/rag/answer (token)
    G->>G: request id, rate limit, authenticate, resolve workspace, permissions
    G->>O: question + user context
    O->>O: answer cache lookup (key includes permissions + versions)
    O->>Q: language, PII, injection check, intent, routing, understanding, rewrite, expand
    Q-->>O: query plan (or refusal / clarification / lookup route)
    O->>R: plan + ACL scope (applied in SQL)
    R->>R: up to 24 lists in parallel, timeouts, breakers, partial results
    R->>F: ranked lists
    F->>F: normalise, group, exact dedupe, RRF, rerank, near-dedupe, authority, MMR
    F-->>O: candidates + evidence sufficiency
    O->>R: refine (max 2 rounds) if insufficient
    O->>X: select, expand, table-aware, compress, token budget, build context
    X->>M: versioned prompt (instructions, query, delimited evidence)
    M-->>O: structured answer (streamed)
    O->>V: citations, grounding, contradictions, hallucination, redaction, guardrails
    V-->>O: verified answer + confidence, or refusal
    O-->>C: answer + citations + trace id (SSE events)
    O->>O: audit + trace + metrics + feedback hook
```

Every step writes to one `RagTrace` object carrying the correlation id; the trace is stored (redacted) and exposed by id.

## 4. Folder structure (all under `backend/app/`)

```
gateway/        routers v1 (public, auth, internal, admin), error envelope, middleware (request id, CORS, limits), health
identity/       auth (tokens, password, lockout, reset), tenancy, rbac, api_keys, audit
safety/         pii, injection, output_policy, redaction
query/          language, intent, router, understanding, rewrite, expand, decompose, filters
retrieval/      orchestrator (async), resilience (timeout, retry, breaker), fallback, rerank, freshness, authority, sufficiency, refinement
search/         (existing) dense, sparse, hybrid, colbert, multivector, result_fusion, access, filters
context/        diversity, expansion, tables, compression, token_budget, builder
prompts/        template store, assembly, versions
generation/     client interface, openai-compatible adapter, ollama adapter, streaming
verification/   citations, links, grounding, hallucination, contradiction, confidence, refusal
caching/        query cache, embedding cache, answer cache, invalidation epochs
feedback/       capture + query
experiments/    deterministic assignment, exposure tracking
observability/  logging, tracing, metrics, alert rules
evaluation/     golden dataset, metrics, runner, reports (CLI + CI)
rag/            container.py (composition root), orchestrator.py, models.py, settings.py
```
Files stay near 250 lines; kebab/snake naming per the repo rules.

## 5. Database (Alembic, each migration additive and lock-safe)

Rule from the `0010` finding: **never rewrite `document_chunks`** (no new columns on it, no generated columns). Side tables only.

| Migration | Tables / changes |
|---|---|
| 0011 search side table | `document_chunk_search (chunk_id PK/FK cascade, content_tsv, GIN)` filled by a trigger + batched backfill; replaces the generated column from `0010` before it ships |
| 0012 identity | `workspaces`; extend `users` (workspace_id, email, status, failed_attempts, locked_until, email_verified_at); `roles`, `permissions`, `role_permissions`, `user_roles`; `api_keys` (hash only); `refresh_tokens` (hash, family id, rotated_at, revoked_at); `password_resets`; `login_events` |
| 0013 access | `document_acl (workspace_id, document_id|folder|case, principal_type, principal_id, permission, effect)`, deny-by-default; `controlled_vocab (courts, statutes, doc types)` |
| 0014 conversations | `conversations`, `messages` (workspace, user, role, content, language, trace_id) |
| 0015 traces + audit | `rag_requests` (trace root: ids, intent, plan, flags, latencies, status); `rag_trace_events` (stage, redacted payload); `audit_events` append-only with hash chain (each row stores the hash of the previous one), insert-only privileges |
| 0016 prompts + experiments | `prompt_templates`, `prompt_versions` (language, task, system text, output schema, safety rules, eval metadata, status), `experiments`, `experiment_assignments`, `feature_flags`, `workspace_settings` |
| 0017 feedback + cache epochs | `feedback` (kind, comment, links to request, chunks, prompt version, model version, answer version); `index_epochs` (bumped on version/index change, used in cache keys) |
| 0018 evaluation | `golden_questions`, `eval_runs`, `eval_results` |

`workspace_id` is added to the new tables only. Existing ingestion tables are not touched; workspace scoping for documents comes from
`document_acl` and a `document_workspace` mapping table (default: everything belongs to the single workspace).

## 6. API (versioned, `/api/v1`, one error envelope)

Error envelope: `{"error": {"code": "RATE_LIMITED", "message": "...", "request_id": "...", "details": {...}}}`. Every response carries
`X-Request-ID`. Routes are split: `/api/v1/public` (health), `/api/v1/auth`, `/api/v1/rag`, `/api/v1/search`, `/api/v1/internal`, `/api/v1/admin`.
Existing `/api/search/*` and `/api/*` stay working (backward compatible) and are mirrored under `/api/v1`.

Main contract (`POST /api/v1/rag/answer`, also `/stream` for Server-Sent Events):
```json
{ "question": "string (1-2000)", "conversation_id": "uuid|null", "filters": {"court": null, "case_number": null,
  "date_from": null, "date_to": null, "document_type": null, "language": null, "folder": null},
  "options": {"stream": false, "as_of": null, "max_refinements": 2} }
```
```json
{ "request_id": "uuid", "trace_id": "uuid", "status": "answered|refused|needs_clarification|degraded",
  "answer": {"text": "string", "language": "ta|en|mixed", "claims": [{"text": "", "support": "supported", "citation_ids": ["c1"]}]},
  "citations": [{"id": "c1", "chunk_id": 1, "document_id": 1, "version": 2, "pages": [3, 4], "section": "FACTS", "link": "/doc/..."}],
  "confidence": "high|medium|low|insufficient",
  "extracted_filters": {"applied": {}, "suggested": {}}, "refusal": {"reason": "", "next_steps": []},
  "degraded": {"is_degraded": false, "failed_components": []}, "usage": {"tokens_in": 0, "tokens_out": 0, "latency_ms": 0} }
```
SSE events: `meta`, `token`, `citation`, `verification`, `done` (final text, citations, confidence; final persisted answer equals the streamed text), `error`.
Other routes: `/auth/login|refresh|logout|reset|verify`, `/rag/feedback`, `/rag/trace/{id}`, `/search/*` (existing), `/admin/users|settings|flags|experiments|prompts|audit`, `/internal/*` (service token), `/health/live|ready`, `/metrics`.

## 7. Configuration

One typed `Settings` tree (Pydantic v2, validated at start-up, secrets only from env/files, never logged). Groups and key variables:

| Group | Examples |
|---|---|
| core | `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`, `REQUEST_MAX_BYTES` |
| auth | `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_SIGNING_KEY` (file), `ACCESS_TOKEN_MINUTES=15`, `REFRESH_TOKEN_DAYS=7`, `LOCKOUT_ATTEMPTS=5` |
| rate limits | `RATE_LIMITS_JSON` per role/endpoint/tenant, `RATE_LIMIT_BACKEND=redis` |
| retrieval | `RETRIEVAL_DEADLINE_MS=1500`, `PER_SEARCH_TIMEOUT_MS`, `FUSION_*` (exists), `SEARCH_COLBERT_ENABLED`, `SEARCH_MULTIVECTOR_ENABLED` |
| query | `QUERY_REWRITE_ENABLED`, `QUERY_MAX_VARIATIONS=4`, `QUERY_DECOMPOSE_MAX_DEPTH=2` |
| rerank | `RERANK_ENABLED`, `RERANK_TOP_N=50`, `RERANK_MODEL`, `RERANK_TIMEOUT_MS` |
| context | `CONTEXT_MAX_TOKENS`, `MMR_LAMBDA`, `EXPANSION_MODE` |
| generation | `GENERATION_BASE_URL`, `GENERATION_MODEL`, `GENERATION_API_KEY`, `GENERATION_ALLOW_REAL_DATA=false`, `GENERATION_TIMEOUT_S` |
| safety | `PII_MODE=mask|block|off`, `INJECTION_MODE=block|downgrade|log` |
| cache | `QUERY_CACHE_TTL_S`, `ANSWER_CACHE_ENABLED` |
| observability | `OTEL_EXPORTER_ENDPOINT`, `METRICS_ENABLED` |
Environment-specific values live in `.env.<env>` files; workspace overrides live in `workspace_settings`.

## 8. Core domain models (typed, immutable dataclasses / Pydantic)

`RequestContext` (request id, user, workspace, roles, permissions, scope) · `QueryPlan` (language, intent, route, understanding, variations, sub-questions, filters, flags) ·
`ChunkRef` / `Evidence` (the fusion models that exist) · `Candidate` (chunk + rrf + rerank + authority scores) · `EvidenceVerdict` (sufficient | insufficient | conflicting | needs_clarification, reasons) ·
`ContextBundle` (ordered chunks, token counts) · `PromptRecord` (template id/version, hash, model, context ids) · `Answer` (claims, citations, confidence, status) · `RagTrace`.

## 9. Service interfaces (all `Protocol`s, one default adapter each)

`Authenticator`, `Authorizer`, `RateLimiter`, `LanguageDetector`, `PiiDetector`, `InjectionDetector`, `IntentClassifier`, `QueryRouter`, `QueryUnderstander`,
`QueryRewriter`, `QueryExpander`, `QueryDecomposer`, `FilterExtractor`, `Retriever` (one per search method, returns the common result), `RetrievalOrchestrator`,
`ResultFuser` (exists), `Reranker`, `AuthorityScorer`, `SufficiencyChecker`, `DiversitySelector`, `ContextExpander`, `ContextCompressor`, `TokenCounter`,
`PromptStore`, `PromptAssembler`, `Generator`, `CitationValidator`, `GroundingVerifier`, `ContradictionDetector`, `OutputPolicy`, `ConfidenceScorer`,
`Cache`, `FeedbackStore`, `ExperimentAssigner`, `Tracer`, `AuditLog`, `MetricsSink`.
Rule: deterministic first (regex, controlled vocabularies, the existing case-number/court/date parsers in `pipeline/case_metadata.py`); the model is used only for
hard cases and always returns strict JSON that is validated and then checked by rules.

## 10. Design of the main pipelines

- **Retrieval.** An asyncio orchestrator runs the plan's searches in a bounded pool (blocking psycopg calls in worker threads, one connection each). Global
  deadline 1.5 s, per-search timeout, retry with jittered backoff for transient errors, a circuit breaker per dependency (database, ColBERT, reranker, generator).
  A failed search is dropped and the run is marked `degraded`; dense failing falls back to sparse + metadata; all failing returns "system unavailable", never an
  invented answer. ACL scope is part of every SQL query (already how `search/` works).
- **Fusion.** Exactly the existing `result_fusion` (normalise, group, exact dedupe, RRF), then rerank the top 50, then near-duplicate suppression (after reranking, as
  specified; today it runs after RRF and will move), then authority weighting (explainable weights), then MMR diversity.
- **Evidence and refinement.** Deterministic sufficiency check (minimum relevant chunks, score threshold, required entities present, no unresolved conflict) before any
  generation. Refinement loop max 2 rounds; each round stored in the trace.
- **Context.** Section/page expansion only when it adds needed text and the token budget allows; tables kept whole with headers; extractive compression first.
  Token counts use the generation model's real tokenizer through a `TokenCounter` interface (a model change swaps the counter).
- **Prompting.** Templates versioned in the database with an evaluation record; system instructions, user query and evidence are separated by random per-request
  delimiters; document text is passed as data inside the delimiters and never as instructions.
- **Verification.** Citations must exist in the supplied context, be authorised, and be live. Claims are split and checked against the cited chunks deterministically
  (numbers, dates, case numbers, party names, quoted text), with an optional local verifier. Unsupported claims are removed or flagged; high risk means regenerate once,
  then downgrade or refuse. Conflicting sources are disclosed, never silently resolved.
- **Observability.** JSON logs with request id, workspace, user role (no raw query or chunk text); OpenTelemetry spans per stage; Prometheus metrics per section 58 of the brief.

## 11. Testing strategy

Unit tests for every domain service (pure logic, no database). Integration tests against a throwaway Postgres (the pattern already used for search). Contract tests
pin the JSON schemas above, so the existing chat UI cannot be broken silently. Security tests: authorisation bypass per endpoint, cross-workspace access, prompt-injection
corpus, token replay and rotation, log scrubbing. Fault-injection tests: each dependency down or slow. Load tests (Locust) at the assumed concurrency. End-to-end tests with a
fake generator (deterministic) so they run in CI without any model. Mutation spot-checks on security-critical code (as done for fusion and access).

## 12. Evaluation plan

Golden dataset (`golden_questions`): question, language, expected answer, expected chunks/pages, required entities, acceptable refusal conditions, difficulty, source.
It **must be labelled by a lawyer** (start with 50-100 questions in Tamil and English); I can only generate candidates. Metrics: recall@k, precision@k, MRR, nDCG, citation
precision and coverage, groundedness, answer correctness, hallucination rate, refusal correctness, latency, cost. CI runs retrieval metrics on every change to chunking,
embeddings, search, fusion, reranker; generation metrics run on prompt/model changes. Reports are Markdown with a regression diff against the last accepted run.

## 13. Deployment

Docker Compose now: add `rag-api` role to the existing API image (same codebase, separate service for scaling later), `rag-worker` for background tasks, optional `reranker`
service, `otel-collector` + Prometheus/Grafana profile (off by default on this PC to save RAM). Stateless services, config from env, health/readiness probes, graceful shutdown,
no local state outside Postgres/Redis: this maps to Kubernetes Deployments later without a rewrite. Memory budget on this PC (15.6 GB, of which the OS, IDE and browsers use
about 8 GB): Postgres 1 GB, Redis 0.2, RabbitMQ 0.3, API + e5 1.5, embed worker 2 each, reranker 1: tight, so heavy optional parts stay off until there is a bigger machine.

## 14. Security threat model (main items)

| Threat | Mitigation |
|---|---|
| Cross-user / cross-workspace data leak | deny-by-default ACL in SQL, re-check before returning, workspace on every query, tests per endpoint |
| Prompt injection from documents or queries | detection, per-request delimiters, instructions never mixed with evidence, output verified against evidence, no tool access for the model |
| Token theft/replay | 15-minute access tokens, rotating refresh tokens with family revocation, hashes only in the database |
| Brute force / abuse | lockout, Redis sliding-window limits per user/tenant/IP/key |
| Confidential text in logs or traces | scrubbed logs, redacted trace payloads, hashes and offsets instead of text |
| Client data sent outside | `GENERATION_ALLOW_REAL_DATA=false` by default; real data only to a generator you have approved; the setting is audited |
| Audit tampering | append-only table with a hash chain and insert-only database role |
| Fabricated citations | citations validated against the supplied, authorised, live chunks only |
| Poisoned documents | injection scan at ingestion time is out of scope for now; scan at retrieval time and flag |

## 15. Performance and cost (latency budget, p95, no model time)

Gateway + auth 30 ms · query processing 150 · retrieval 600 (parallel; the 36k-chunk test showed dense 40-160 ms filtered, sparse 10-700 ms) · fusion + dedupe 80 · rerank
300 (GPU) or 1.5-2.5 s (CPU, so off by default) · context + prompt 60 · verification 250. Model time (3-10 s) comes on top and depends on your choice. Cost is only
model tokens and electricity; a hosted model at the OpenRouter price seen today is about $0.0003 per question, which is why the model choice is mostly a privacy question.

## 16. Rollout and rollback

Every capability has a flag, default off, enabled per workspace: ship dark, enable for admin only, then a pilot group, then everyone. Old `/api/*` routes stay. Each
migration is additive and has a downgrade. Rollback = flip the flag (instant) or redeploy the previous image (migrations stay compatible). A/B experiments assign by hash of
the user id so a user keeps the same arm.

## 17. Milestones (each shippable, each ends with tests green and docs)

| # | Scope | Layers | Exit criteria |
|---|---|---|---|
| **M0** | Stabilise search: side-table migration (no table rewrite), re-measure dense/sparse at 36k and 500k rows, finish mutation checks, commit | 21, 24-27 | migration under 5 s lock on 36k rows; benchmarks recorded |
| **M1** | Gateway foundation: `/api/v1`, error envelope, request ids, health, settings tree, logging, metrics skeleton, Redis rate limiting, validation | 1, 2, 6, 57-58 (basic) | contract tests green; 429s with retry-after |
| **M2** | Identity: tokens, lockout, reset (if SMTP), workspaces, RBAC, document ACL, audit chain | 3, 4, 5, 19 | cross-workspace and bypass tests green |
| **M3** | Query pipeline (deterministic): language, PII, injection, intent, routing, understanding, filter extraction, rewrite, expansion, decomposition | 8-17 | routing table covered by tests; golden-set tooling in place |
| **M4** | Retrieval orchestration: async plan, timeouts, breakers, fallback, reranker interface, freshness/as-of, authority, sufficiency, refinement, MMR | 20-23, 28-33 | fault-injection tests green; degraded mode proven |
| **M5** | Context and generation plumbing: expansion, tables, compression, token budget, builder, prompt store, assembly, generator interface + streaming (fake generator in CI) | 34-43 | prompts reproducible; SSE matches persisted answer |
| **M6** | Verification: citations, links, grounding, hallucination, contradiction, redaction, guardrails, confidence, refusal | 44-53 | injection/grounding corpora pass; no unvalidated citation escapes |
| **M7** | Caching, feedback, A/B, full tracing and alerts | 7, 54-58 | cache never serves across permissions (tested) |
| **M8** | Evaluation framework + CI gates + reports | 59 | baseline report stored; regression diff in CI |

Layers 8-17 and 31-33 are deterministic-first, so they can ship before any model is available. M5-M6 are built and tested against a fake generator until the real
model is set up.

## 18. Risk register

| Risk | Impact | Mitigation |
|---|---|---|
| Hardware (4 GB VRAM, 15.6 GB RAM) cannot host the reranker and a useful model together | slow or no reranking/generation | everything behind interfaces; reranker off by default; plan for a bigger machine |
| Tamil quality of e5, rerankers and verifiers is unmeasured | wrong retrieval/refusals in Tamil | lawyer-labelled Tamil golden set before enabling features by default |
| No labelled golden data | cannot prove quality | M3 builds the labelling tool and imports candidates; needs your lawyers' time |
| Auth scope creep (email, reset, API keys) | schedule | SMTP-dependent features isolated behind flags |
| Free/hosted model privacy | confidentiality breach | default block of real data, audited switch |
| Migration locking live tables | outage during auto-deploy | side tables only; measured lock time is a CI gate |
| ColBERT storage and CPU cost (millions of rows) | disk/time | optional, per-document indexing first |
| Single PC is a single point of failure | downtime | document backup/restore; stateless services for later move |
| Legal-advice boundary | professional risk | output policy defaults to "information from documents only"; refusals tested |
| Prompt injection via ingested documents | wrong or leaking answers | delimiters, output verification, retrieval-time scan |

## 19. Decisions needed before M1 starts

1. Confirm or correct the assumptions in section 1 (tenancy, users, compliance).
2. SMTP sender for verification/reset emails, or skip those two features for now.
3. Who labels the Tamil/English golden questions, and how many can be ready for M3?
4. Approve the milestone order, or move something earlier.
