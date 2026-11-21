# Search layer

Backend search over the existing `document_chunks` table (PostgreSQL + pgvector). No new database, no external service,
no change to the ingestion pipeline. There is no UI here: the chat UI calls these endpoints.

Code: `backend/app/search/` (services) and `backend/app/api/search.py` (routes). Migration: `0010_search_layer`.
Not part of this layer: query expansion, reranking, answer generation.

## What is searched

Only chunks that are **live**: `embedding_model_version` equals the live tag (staging chunks of a re-run are never
returned) **and** the chunk's version is `ACTIVE` (a new document's chunks carry the live tag while its job is still
running, but are not searchable until acceptance passes). Every method returns these fields per hit:
`chunk_id, document_id, document_version_id, content, metadata, start_page, end_page, section_title, paragraph_numbers`
plus the method's scores.

## Endpoints (all `POST`, JSON body, login required)

| Endpoint | Method | Always on |
|---|---|---|
| `/api/search/dense` | cosine similarity on `embedding` | yes |
| `/api/search/sparse` | PostgreSQL full-text on `document_chunk_search.content_tsv` | yes |
| `/api/search/hybrid` | dense + sparse in parallel, merged with RRF | yes |
| `/api/search/colbert` | late interaction (MaxSim) | `SEARCH_COLBERT_ENABLED=true` |
| `/api/search/multivector` | chunk / section / page / table vectors | `SEARCH_MULTIVECTOR_ENABLED=true` |
| `GET /api/search/methods` | what exists, what is on, how much is indexed | - |

Common body: `{"query": "...", "top_k": 10, "filters": {...}}` (`top_k` 1-100, `query` 1-1000 characters).
Response: `{method, query, top_k, count, took_ms, results: [hit, ...]}`.
A disabled optional method answers `404`; one that is enabled but not indexed (or set up with the wrong sizes) answers `409`.

### Metadata filters (`filters`)

All given filters must match. They are conditions of the SQL query itself, for every method, never a pass over the results
(so `top_k` is filled from inside the filter).

| Field | Meaning |
|---|---|
| `court` | part of the court name, any case |
| `case_number` | `"WP 1234/2024"`, `"W.P. No. 1234 of 2024"` (normalised to the stored form) |
| `document_type` | `petition`, `affidavit`, `judgment_order`, ... |
| `language` | `tamil`, `english`, `mixed` |
| `folder` | part of the folder path |
| `date` / `date_from` / `date_to` | the document date (`YYYY-MM-DD`); chunks of documents with no detected date never match a date filter |
| `document_ids` | list of document ids |
| `version` | document version number |

Equality-style filters use `metadata @> ...` (the GIN index on `metadata`); `court` and `folder` are case-insensitive substring tests.

### Dense

The question is embedded with the same model and normalisation as ingestion, with the `query: ` prefix that goes with the
`passage: ` prefix ingestion used (`search/query_embedder.py`, model shared with `pipeline/embed_stage.py`).
`score` = cosine similarity. Filtered HNSW searches turn on pgvector's iterative scan (`hnsw.iterative_scan`), so a selective
filter still returns `top_k` rows.

### Sparse (lexical)

`content_tsv` lives in the side table `document_chunk_search` (one row per chunk, `to_tsvector('simple', content)`, GIN index). A trigger
on `document_chunks` keeps it in step for every new or changed chunk, and deleting a chunk deletes its row (`ON DELETE CASCADE`), so
ingestion code is unchanged and `document_chunks` itself is never altered. The `simple` configuration does no
stemming and has no stop words, so Tamil words, case numbers (`1234/2024`), abbreviations (`w.p`) and names match exactly.
Body field `mode`:

- `any` (default): OR of the words, more matching words rank higher; very common English words (the, of, and...) are left out
- `all`: every word must be present
- `phrase`: the words in this order
- `websearch`: quotes, `OR` and `-word`

`score` = `ts_rank_cd` (cover density, scaled to 0-1 as `rank / (rank + 1)`; no length dampening, because chunks are already bounded to 100-500 tokens and dampening ranked a long chunk with all four query words below short chunks with two). **This is Postgres full-text ranking, not true BM25**: it
rewards words that occur close together but has no inverse-document-frequency term. Text is only ever passed as a query
parameter, never built into SQL.

### Hybrid

Dense and sparse run at the same time (two threads, two connections) with the same filters, each fetching `candidates`
hits (default 50, max 200, never fewer than `top_k`). Results are merged by `chunk_id` with Reciprocal Rank Fusion,
`score = sum of 1 / (60 + rank)` over the lists a chunk appears in. Each hit adds `dense_rank`, `dense_score`, `bm25_rank`,
`bm25_score` (null when that search did not return the chunk) and `rrf_score`. No reranking.

### ColBERT (optional)

Late interaction: every token has its own vector, and a chunk's score is the sum, over the question's tokens, of the best
cosine match among the chunk's token vectors (MaxSim). In one SQL statement: each question token fetches its nearest stored
token vectors (HNSW index, filters applied), their chunks vote, the most-voted `COLBERT_MAX_CANDIDATES` chunks get the exact
MaxSim. `score` = MaxSim sum, `score_per_token` = the sum divided by the question's token count.

Tables: `document_chunk_token_embeddings` (`halfvec(COLBERT_DIM)`, HNSW cosine index) and `document_chunk_colbert_status`
(which chunks are indexed, with which model and text hash). Both are removed with the chunk (`ON DELETE CASCADE`), so a
reprocess or rollback never leaves stale vectors.

Indexing (not automatic, not part of the pipeline):

```
python -m app.search.colbert_index [--document-id N] [--limit N] [--batch-size 8] [--reindex]
```

It indexes live chunks that have no token vectors, or whose text or model changed, one batch per transaction, so it can be
stopped and restarted. **Cost:** about one row per token. A 400-450 token chunk is ~400-450 rows, each a `COLBERT_DIM`
half-precision vector (2 bytes per dimension, so ~260 bytes at 128 dims plus row overhead): the ~36,000 chunks of the live
database would be roughly 15 million rows, around 5 GB for the table plus its indexes (the HNSW index adds several GB), and
hours of CPU encoding. Try `--document-id` or `--limit` first.

| Setting | Default | Meaning |
|---|---|---|
| `SEARCH_COLBERT_ENABLED` | `false` | switch the endpoint on |
| `COLBERT_MODEL` | the dense embedding model | any local `transformers` encoder (no remote code) |
| `COLBERT_DIM` | `128` | stored vector size; larger encoder outputs are shrunk with a fixed orthogonal projection. The column size is fixed by the migration (it reads `COLBERT_DIM` when it runs); a mismatch is reported as `409` |
| `COLBERT_MAX_TOKENS` | `512` | tokens read per chunk |
| `COLBERT_QUERY_PREFIX` / `COLBERT_DOC_PREFIX` | `query: ` / `passage: ` | e5 prefixes; set both empty for models without them |
| `COLBERT_HITS_PER_TOKEN` | `40` | nearest token vectors fetched per question token |
| `COLBERT_MAX_CANDIDATES` | `100` | chunks that get the exact score |

**Quality note.** The default model is the e5 used for dense search, taking its per-token hidden states. It was not trained
for late interaction. It works (checked on small samples) but a purpose-trained ColBERT checkpoint will normally rank better:
switch with `COLBERT_MODEL` and the prefixes, re-run the migration size if its width differs, and `--reindex`. Measure on real
questions before relying on it.

### Multi-vector (optional)

Table `document_chunk_vectors`, one HNSW index, four kinds of vector:

| Kind | Vector | Built from |
|---|---|---|
| `chunk` | the chunk's own embedding | a copy of `document_chunks.embedding` |
| `section` | one per section with 2+ chunks | the mean of that section's chunk embeddings |
| `page` | one per page covered by chunks | the mean of the chunk embeddings covering that page |
| `table` | the table rows of a chunk | the embedding model, on the table lines only (chunks flagged `has_table`) |

Every row is anchored to one chunk (the first chunk of the section/page), so the metadata filters apply to it like to any
chunk, and rows disappear with the chunk. A section or page hit is resolved to the chunk inside it that is closest to the
question (the filters apply again there). A chunk reached through several vectors is returned once: `score` is its best
cosine similarity, `matched_kind` which vector won, `kind_scores` the best score per kind. Body field `kinds` limits the search
to some kinds.

Indexing (chunk, section, page need no model, only SQL over existing embeddings):

```
python -m app.search.multivector_index [--document-id N] [--kinds chunk,section,page,table] [--reindex]
```

Safe to repeat: existing vectors are kept (sections and pages are refreshed), `--reindex` deletes and rebuilds the chosen kinds.
Enable with `SEARCH_MULTIVECTOR_ENABLED=true`.

## Deploying

Migration `0010` is additive and lock-safe (the previous code keeps working): four new tables (the full-text side table, ColBERT status
and token vectors, multi-vector) and a trigger. `document_chunks` is **not altered, rewritten or indexed**. The slow work (backfill, GIN
index) runs first with no lock on `document_chunks`; the statements that need a lock on it (foreign keys, trigger) come last, together,
and `lock_timeout` makes the migration fail fast instead of queueing behind a long transaction. **Rule for every later migration:** never
alter, rewrite or index `document_chunks` (`tests/test_migration_safety.py` fails the build if one does); put new data in a side table.
The auto-deploy takes a database backup first because the commit contains a migration. Search endpoints load the embedding
model in the API process on first use (about 1 GB; the ColBERT encoder loads a second copy when used).

## Tests

- `tests/test_search_logic.py`: filters, query building, fusion, MaxSim helpers, validation (no database).
- `tests/test_search_db.py`, `tests/test_search_db_optional.py`: dense, sparse, hybrid, ColBERT and multi-vector against a
  throwaway database created from the real migrations. They are skipped unless `SEARCH_TEST_ADMIN_URL` points at a server
  where a database can be created, e.g. `postgresql://user@localhost:5432/postgres` (never use the live database).
