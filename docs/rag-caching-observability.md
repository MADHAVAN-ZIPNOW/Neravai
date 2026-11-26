# RAG caching and observability (Phase A6)

A6 makes the answer path faster to operate and easier to debug without changing what an answer is. It adds two caches (both **off** by default), one
trace per request, and bounded metrics. It never weakens A3 (exact quotes, refusal first, confidence at most medium), A4 or A5.
Code: `backend/app/rag/cache/`, `backend/app/rag/observability/`, `backend/app/rag/ops/settings.py`, `backend/app/api/rag_ops.py`.

## Settings (exact names; validated at start-up)

| Variable | Default | Notes |
|---|---|---|
| `RAG_CACHE_ENABLED` | false | master switch; a cache runs only when this AND its own flag are true |
| `RAG_QUERY_CACHE_ENABLED` | false | retrieval results (chunk ids and scores only) |
| `RAG_ANSWER_CACHE_ENABLED` | false | verified answers, sealed, revalidated on every read |
| `RAG_CACHE_BACKEND` | memory | `memory` (this process only) or `redis` (shared by all API processes, kept across restarts). `redis` is used only with a valid `RAG_CACHE_KEY_SECRET` and a reachable Redis; otherwise the in-memory cache is used and the reason (`secret_missing`, `secret_invalid`, `redis_unavailable`) is logged as `rag.cache redis_cache_not_started`. Redis keys all start with `ragcache:`; nothing else in Redis is read or deleted. Choosing a backend does not switch any cache on |
| `RAG_CACHE_KEY_SECRET` | (random per process) | hex or base64 of at least 32 random bytes; required for the Redis backend (see `.env.example`) |
| `RAG_CACHE_TTL_SECONDS` | 300 | 1 to 3600; for Redis this is the native key expiry |
| `RAG_CACHE_MAX_ENTRIES` | 1000 | per cache, least recently used evicted first (1 to 20000) |
| `RAG_CACHE_REVALIDATE_ON_READ` | true | **cannot be set to false** (start-up refuses it) |
| `RAG_TRACING_ENABLED` | true | traces hold codes and counts only |
| `RAG_METRICS_ENABLED` | true | bounded labels only |
| `RAG_TRACE_SENSITIVE_DATA` | false | **cannot be set to true** (start-up refuses it) |
| `RAG_METRIC_SENSITIVE_DATA` | false | **cannot be set to true** (start-up refuses it) |
| `RAG_TRACE_BUFFER_SIZE` | 200 | recent traces kept in memory for the admin view (0 = none) |

Storage: in memory, in the API process only (no Redis, no PostgreSQL table, no new dependency, nothing on disk). A restart empties both caches.

## Cache keys (`cache/keys.py`)

A key is HMAC-SHA256, with a secret drawn at random when the process starts, over every input that can change a result:

- question (Unicode NFC, single spaces, case kept), detected language, conversation history, `as_of`;
- caller filters (all of them), the user name and role, the AccessScope (folders, case numbers, document ids, unrestricted flag);
- live-version state: a fingerprint of every live chunk of every ACTIVE version (count, highest id, sum of ids, sum of version ids), read from
  the database on every lookup (`cache/live_state.py`);
- the live embedding tag, the access-rules policy (hash of `SEARCH_ACCESS_RULES_JSON`), the API contract version (`rag-answers.v1`), a cache
  format version;
- prompt versions AND content hashes (answer and query-intelligence prompts);
- all of `RagSettings` except the operations block: retrieval (plan, top_k, deadlines, caps, authority), query intelligence, quality, reranker,
  model name and options (seed, window, output length), token budget, refusal policy (advice, confidence ceiling, quote length);
- query cache only: the retrieval plan itself (every query and id, methods, top_k, hard and metadata filters).

The key material is never stored. A second HMAC of the same material is the key that seals the entry (below), so an entry can only be opened
by a request with the same question, user, scope and filters. Tests: `tests/test_cache_keys.py` (one test per component).

## What is stored

| Cache | Value (sealed) | Safe metadata (plain) |
|---|---|---|
| query | per query and method: `[chunk_id, score, version_id]`; the search runs (method, status, timings) | version ids, document ids, `(chunk_id, version_id)` pairs, counts, contract |
| answer | the final API response (`RagAnswer`) only, trace id blanked | the same ids, the answer status code, contract |

Never stored: question text, query or rewrite text, entity values, chunk text, compressed text, prompts, the raw model reply, claims or
evidence. **Sealing**: the value is encrypted and authenticated (HMAC-SHA256 counter-mode key stream, encrypt-then-MAC, random nonce; standard
library only) with the request-derived key. The answer cache has to hold the answer to return it; it holds it only in this sealed form.

## Rules

Query cache (`cache/query_cache.py`): wraps the `retrieve` stage. On a hit no search runs; the cached chunk ids are first checked again in SQL
(live, ACTIVE, same version, AccessScope, caller filters), and fusion then reloads every chunk from the database under the same conditions,
so text always comes fresh. Not cached (passed straight through): model-made rewrites, multi-query extra queries, decomposition
sub-questions, refinement rounds (the refine stage uses the plain retrieval stage), degraded or unavailable retrieval, `as_of`.
Understanding, language detection, entity extraction, rule rewrites and the plan are NOT cached: they take well under a millisecond and caching
them would only add a place where entity values or rewrites live.

Answer cache (`cache/answer_cache.py`): looked up first. Written only for a verified answer (`answered` or `conflicting`, text, citations
with quotes, no refusal), not degraded, every evidence item still live and authorised at write time, and the live state unchanged while the
answer was computed. Refusals, `unavailable`, decomposed (combined) and degraded answers are never cached. Before a cached answer is returned
(`cache/revalidate.py`) it must: open and parse under the same contract; have every cited chunk still live, ACTIVE, same version, allowed by
the AccessScope and the caller filters (one SQL query, the same fragments every search uses); still point at the same document, version,
pages and section; have every quote still found exactly in the chunk's current text; have no source link; stay within `RAG_MAX_CONFIDENCE`.
Any failure deletes the entry and the answer is computed fresh. A cached answer gets the new request's trace id.

Failures: a lookup, revalidation or write error is counted, traced and logged by type name; the request then runs normally. A cache error
can never turn into an answer error.

## Invalidation

| Trigger | How |
|---|---|
| a document version changes, a document becomes non-live, chunks are swapped | the live-version fingerprint is part of every key; when this process sees it change it also empties both caches (`live_state_changed`) |
| AccessScope or caller filters change | part of every key, and re-checked in SQL on every read |
| prompt, model, retrieval, quality, reranker, token-budget or refusal configuration | part of every key (settings change needs a restart, which empties the caches anyway) |
| security policy (`SEARCH_ACCESS_RULES_JSON`) | part of every key |
| time | TTL (`RAG_CACHE_TTL_SECONDS`) |
| size | `RAG_CACHE_MAX_ENTRIES`, least recently used first |
| explicit | `POST /api/v1/rag/cache/invalidate` (admin): `{"cache": "all"|"query"|"answer", "document_ids": [...], "version_ids": [...]}` |
| failed revalidation | that entry is deleted |
| a document is deleted (`DELETE /api/documents/{id}`; deletion is permanent, there is no soft delete) | `services/job_actions.delete_document` calls `cache_hooks.document_deleted` after the commit: every answer and retrieval entry that depends on the document goes (trigger `documents`) |
| a version is activated: an update, a re-run, a page review, an archived or older version coming back live | `pipeline/acceptance_stage.acceptance` calls `cache_hooks.version_activated` after the swap is committed: entries that depend on the document or on its previous versions go (trigger `documents`) |
| "start fresh" (every table is emptied and ids restart) | `services/fresh_start.start_fresh` calls `cache_hooks.everything_changed("start_fresh")`: every entry goes |
| knowledge-graph data changes (`KG_ENABLED=1`) | the **graph revision** is part of every graph-dependent key (answer cache, and the query cache when the plan searches the graph), so entries built under the old revision cannot be reached again, in any worker, on either backend. The revision is a counter on a `SchemaMeta` node in Neo4j (`kg/graphstore/revision.py`) that `writer.write_batch` moves **inside the batch's own transaction, and only when a fingerprint of the touched graph (nodes, edges, properties; not timestamps or the extractor version) differs before and after the write**. A re-run that writes the same data changes nothing; a batch that fails verification rolls back with its bump. After a committed, really-changed batch `Ingestor._write` calls `cache_hooks.graph_changed(document_ids)` (trigger `graph_changed`): entries that depend on those documents are dropped at once, those for other documents age out by TTL. If the revision cannot be read (Neo4j down) the caches are not used for that request. Each process reads the revision at most once per `KG_REVISION_CACHE_SECONDS` (default 1, 0 = every lookup); the process that changed the graph forgets it immediately |
| the access rules change | the policy is in every key and every read is re-checked with the current scope; a process that sees the policy change also empties both caches (`permissions_changed`) |

The lifecycle calls (`rag/cache/lifecycle.py`) reach every `CacheManager` of the process and, with `RAG_CACHE_BACKEND=redis`, the shared Redis store even from a
pipeline worker that has no manager, so every API worker sees the change at once. With the memory backend a worker cannot reach the API's memory: the API drops
those entries on its next request (it sees the live-version fingerprint change) and revalidation refuses anything stale before that. Nothing is invalidated while
both caches are off, a Redis or cache error is logged as a code and never fails the document operation, and only `ragcache:` keys are touched.

Every invalidation is safe at any moment: the worst case is one recomputation.

## Traces (`observability/`)

One trace per request. Through the API the root span is `rag.request`; the service span `rag.answer` joins it (used alone the service makes
`rag.answer` the root). The trace id is the answer's `trace_id`.

| Span | What it covers |
|---|---|
| `rag.request` | API request (method, route, response status, answer status) |
| `rag.auth` | authorisation scope (`enduser.id`, `enduser.role`: the same fields the audit log already holds) |
| `rag.answer` | the service; carries status, refusal reason code, confidence, cache outcome, citations, tokens, model, prompt version, configuration fingerprint |
| `rag.cache.lookup` / `rag.cache.revalidate` / `rag.cache.write` / `rag.cache.invalidate` | per cache (`rag.cache.name`), status `cache_hit` / `cache_miss` / failure with a reason code |
| `rag.stage.<name>` | every pipeline stage: understand, rewrite, plan, retrieve, fusion, diversity, sufficiency, refine, rerank, evidence_diversity, expansion, context, generate, verify (skipped stages appear with status `skipped`) |
| `rag.understand.language`, `rag.understand.entities`, `rag.understand.filters` | language detection, entity extraction (count only), metadata filters (counts only) |
| `rag.search` | one per search run (method, status, attempts, hits, breaker state); a timed-out search has status `timeout` |
| `rag.context.token_budget` | the evidence budget |
| `rag.prompt.assemble` | prompt version, content hash, prompt tokens |
| `rag.llm.queue_wait`, `rag.llm.chat` | waiting for the model gate; the model call (`gen_ai.*` attributes: operation, system, model, max tokens, seed, temperature, input and output tokens, load time, cold start) |
| `rag.verify.citation_extraction`, `.citation_validation`, `.grounding`, `.conflict_disclosure`, `.answer_construction` | citations removed, claims dropped by grounding, conflicts disclosed |
| `rag.api.response` | the audit line |

Each span: name, start, end, duration, status (`success`, `failure`, `skipped`, `timeout`, `cache_hit`, `cache_miss`), error type code,
attributes. Attribute keys are an allow-list (`observability/safe.py`) and values must be numbers, booleans, single codes, the user name, or a
`key=value` stage detail; anything else is dropped and counted (`rejected_attributes`, which tests require to be 0). Names follow
OpenTelemetry conventions where one exists (`gen_ai.*`, `error.type`, `http.*`, `enduser.*`); no OpenTelemetry package is installed.

Export: one JSON line per trace on the `rag.trace` logger, and the in-memory ring buffer behind `GET /api/v1/rag/traces` (recent, newest
first, with the slowest stage) and `GET /api/v1/rag/traces/{trace_id}` (admin only).

## Metrics

JSON at `GET /api/v1/rag/metrics` (admin; the A3 summary is unchanged, the new families are under `metrics`) and Prometheus text at
`GET /api/v1/rag/metrics/prometheus` (admin). Labels only from closed sets; an unexpected value becomes `other` and is counted in
`rag_metric_label_rejections_total` (tests require 0). No user, document, chunk or trace id is ever a label.

| Metric | Labels |
|---|---|
| `rag_requests_total` | endpoint, language, cache (hit, miss, bypass, off, error) |
| `rag_responses_total` | status, model, prompt_version |
| `rag_refusals_total` | reason (refusal code), category (status) — insufficient evidence, advice not permitted, unavailable and the rest |
| `rag_errors_total` | stage, kind (timeout, failure) |
| `rag_timeouts_total` | component (search, llm, rerank, query_model, stage) |
| `rag_cache_lookups_total` / `_writes_total` / `_revalidation_failures_total` / `_invalidations_total`; `rag_cache_entries` (gauge) | cache, outcome / reason / trigger |
| `rag_retrieval_calls_total`, `rag_fusion_calls_total`, `rag_refinement_rounds_total` | none |
| `rag_feature_usage_total` | feature (multi_query, decomposition, rerank, expansion, compression, table_context, query_model, refinement) |
| `rag_rerank_total` | outcome (ok, fallback, failure) |
| `rag_tokens_total` | kind (prompt, output, evidence, query_model) |
| `rag_citations_total`, `rag_claims_total`, `rag_grounding_failures_total` | outcome / kind |
| `rag_stage_duration_ms` (histogram) | stage, status |
| `rag_request_duration_ms` (histogram) | cache |
| `rag_llm_duration_ms`, `rag_llm_cold_start_ms` (histograms) | model |
| `rag_llm_queue_wait_ms`, `rag_prompt_tokens`, `rag_output_tokens`, `rag_evidence_tokens` (histograms) | none |

Cold start: Ollama reports `load_duration`; a load of 1 s or more is recorded as a cold start.

## Logs

Safe fields: trace id, request id, user and role (audit line only, as before), filter names, status, refusal code, confidence, counts, token
counts, latencies, stage names and codes, error type names, cache outcome and reason codes. Forbidden everywhere (logs, traces, metrics,
cache): question, rewritten or extra query, sub-question, entity value, chunk text, compressed text, prompt, raw model reply, claim text,
quote, answer text, document names or contents.

## Operating it

- **Latency**: `GET /api/v1/rag/traces` lists recent requests with their slowest stage; open one by id to see every span's duration.
  `rag_stage_duration_ms` and `rag_request_duration_ms` give the distribution; `rag_llm_duration_ms`, `rag_llm_queue_wait_ms` and
  `rag_llm_cold_start_ms` separate model time, waiting and model loading. A cold start (40-80 s) shows as `rag.llm.chat` with
  `rag.llm.cold_start=true`.
- **Cache effectiveness**: `rag_cache_lookups_total{outcome="hit"}` over all lookups; `rag_request_duration_ms{cache="hit"}` against
  `{cache="miss"}`; `GET /api/v1/rag/cache` for sizes, evictions and expirations. Many `bypass` lookups mean the request shape (multi-query,
  model rewrites) is not cacheable by design.
- **Cache security signals**: `rag_cache_revalidation_failures_total` by reason. `not_live_or_not_authorized` or `chunk_changed` that keeps
  rising while the corpus is not changing means something upstream is wrong (a key that is not specific enough would show up here first:
  revalidation is what stops it); `quote` means chunk text changed under the same id, which ingestion never does. Any non-zero
  `rag_metric_label_rejections_total` or `rejected_attributes` in a trace means code tried to record a value outside the allow-list: treat it
  as a privacy bug.
- **Disable caching safely**: set `RAG_CACHE_ENABLED=false` (or the single cache flag) and restart; or empty the caches without a restart
  with `POST /api/v1/rag/cache/invalidate {"cache": "all"}`. Answers are unaffected either way.
- **Disable tracing or metrics**: `RAG_TRACING_ENABLED=false`, `RAG_METRICS_ENABLED=false` (the metrics endpoint then reports
  `enabled: false`). The stage log lines (`rag.stage`) and the audit line stay.

## Limits

- In-process only: each API worker has its own caches; a multi-worker deployment would see a lower hit rate (still correct).
- The live-version fingerprint is one aggregate query over live chunks on every cached request (and once more before a write).
- Chunk metadata edited in place (same id, e.g. a folder change) does not change the fingerprint; revalidation on read and the write-time
  check catch it because they apply the AccessScope again in SQL.
- The answer cache returns the same wording as the first answer; fresh generation with temperature 0 and a fixed seed gives the same in
  practice, but that is not proven for every Ollama build.
