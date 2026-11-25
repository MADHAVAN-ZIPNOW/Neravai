# Knowledge graph (KG): Phase B, secure ingestion (dry run first)

Status: **INGESTION ONLY / NOT CONNECTED TO RAG.** Nothing here searches the graph or touches RAG. `kg` is not a search method; no file under
`app/rag`, `app/search`, `app/api`, `app/services`, `app/pipeline` or `app/workers` imports the KG (`tests/test_kg_foundation_off.py` enforces it).

## The flow

```
live chunks (Postgres, ACTIVE version, live tag)
  -> AccessScope filter + usable access metadata required          (reader.py)
  -> sample (10-25 chunks, English / Tamil / mixed, spread over documents)
  -> mask identifiers (same length, offsets stay valid)            (privacy.py)
  -> Claude extraction, strict JSON schema, no tools               (claude_extractor.py, prompts.py)
  -> validation against the chunk text; code finds the offsets     (validate.py)
  -> entity resolution, deterministic ids                          (resolve.py, normalize.py)
  -> payload: access on the Chunk node and every edge only         (payload.py)
  -> [dry run stops here, with a report]
  -> batched, verified, idempotent Neo4j write                     (graphstore/writer.py)
```

## Commands (inside the api image; `--work-dir` must be outside the repository: it holds client text)

```
python -m app.kg.ingest_cli --inspect                       # how many live chunks have usable access metadata (read-only)
python -m app.kg.ingest_cli --select-only --sample 12       # which chunks would be used: ids, languages, masking counts (no Claude, no text)
python -m app.kg.ingest_cli --sample 12 --work-dir /work    # DRY RUN (default): extracts + validates + reports, never touches Neo4j
KG_GRAPH_ENABLED=1 python -m app.kg.ingest_cli --sample 12 --work-dir /work --write   # real dev write (Neo4j must be running)
```
`--folder X` limits the ingestion scope (the existing `AccessScope`); `--chunk-id N` picks chunks explicitly (still capped). The cap is 25 chunks: there is
no full-corpus mode. A write is refused unless `KG_GRAPH_ENABLED=1`. The work folder gets `report.json`, `report.md` (counts and codes only) and
`extractions_local.json` (names and quotes, for human review; contains client text).

## Access rules

- Only chunks of an ACTIVE version with the live embedding tag are read; the AccessScope is applied in SQL and again in Python.
- A chunk without a usable `folder_path` or case number is **skipped and counted** (`ACCESS_METADATA_MISSING`); nothing is invented, `workspace_id`
  and `tenant_id` are never used for a decision. Malformed metadata is skipped (`ACCESS_FOLDER_INVALID`, ...).
- **Shared entities carry no access data.** A statute, section, case or court is mentioned by many documents, so access lives on the `:Chunk` node
  and on every edge (`MENTIONED_IN`, `CITED_BY`, `HAS_SECTION`, ... each with its evidence chunk's folder, case numbers, document id and scope).
  An entity is reachable only through an edge whose chunk passes the AccessScope filter (`access_cypher` before traversal, `filter_allowed` after,
  and the existing Postgres checks in `FusionStage` later). `schema.check_properties` refuses access properties on an entity or document, and the
  writer re-checks inside the transaction that no entity carries any.

## Extraction contract

Claude proposes, the code decides. Entity types: LegalConcept, Statute, Section, Case, Court, Jurisdiction, Amendment, Definition, Topic, Date
(**no person type**: no parties, advocates, judges, addresses or personal data). Relationships: HAS_SECTION, INTERPRETS, DECIDED, GOVERNS, AMENDS
(entity to entity) and DEFINED_BY, DEFINED_IN, CITED_BY, COVERED_BY (entity to the chunk). Kept only if: the name is in the chunk text; the quote is in
the chunk text, contains both ends and is at most 300 characters; the types fit the schema; confidence is at least 0.5 (below 0.7 is stored as
`uncertain`); no identifier is inside. Offsets are found by the code, never trusted from the model. Evidence is cut from the **masked** text. The prompt
treats the chunk as untrusted data; a hostile sentence cannot add an entity the text does not contain (tested).

Resolution: exact, normalized, and a small reviewed alias table (the only Tamil/English bridge); fuzzy merge only for LegalConcept/Topic/Definition at
similarity 0.95 with the same digits and script. Similar statutes, sections, cases, courts and amendments are **flagged for review, never merged**.
Ids are deterministic and include `kg_env`.

## Writing

One managed transaction per batch of at most 5 chunks (transient failures are retried by the driver). Inside the transaction: old evidence edges of
these chunks are deleted (a re-run replaces, never duplicates), nodes and edges are MERGEd by deterministic id, orphan entities are removed, then a
read-back must match (chunk count, edge count, access on every edge, none on entities) or the batch rolls back. Only parameters carry data; labels
and relationship types come from the schema whitelist. The first failing batch stops the run and is reported.

## Report (counts and codes only)

chunks read / visible / eligible / selected / skipped (by reason) / access-denied; entities and relationships (unique, mentions, by label and type);
duplicates avoided (mentions merged by kind, already in the graph); conflicts for review; confidence distribution (entities and relationships);
extraction failures (by code); Tamil / English / mixed coverage; extraction quality (grounded rate = accepted / (accepted + rejected by validation),
rejection codes, chunks with no entities, uncertain items); graph write counters and per-batch status.

## Tests

```
docker compose run --rm --no-deps -e DASHBOARD_PASSWORD=test-password-not-default -v "<repo>/backend/tests:/app/tests" api \
  python -m pytest tests/test_kg_*.py -q                                     # 219 tests, no external services
# real Cypher: start a DISPOSABLE Neo4j (no volume) and point the test at it; never at the dev graph
docker run -d --rm --name kg-test-neo4j --network lawyer-ai_default -e NEO4J_AUTH=neo4j/<throwaway> neo4j:5.26.34-community
... -e KG_TEST_NEO4J_URI=bolt://kg-test-neo4j:7687 -e KG_TEST_NEO4J_PASSWORD=<throwaway> api sh -c 'pip install neo4j==5.28.8; pytest tests/test_kg_graph_integration.py'
```
The integration test (7 tests) is skipped unless those variables are set. The `neo4j` package is in `requirements-extra.txt` but the running image
needs a rebuild to contain it.

## Migration 0012: design for approval (NOT written, NOT applied)

**Recommendation: do not create it yet.** Phase B needs no Postgres table: the `Chunk` node already carries `content_hash` and `extraction_version`,
which is enough to see what needs re-extraction, and failures are in the report. Create it only when incremental whole-corpus runs are in scope.

If wanted later, the smallest useful design is one new table, chained from `0011`, touching no existing table:

```
kg_ingest_state
  chunk_id           BIGINT   NOT NULL  REFERENCES document_chunks(id) ON DELETE CASCADE
  kg_env             TEXT     NOT NULL  CHECK (kg_env ~ '^[a-z][a-z0-9_-]{0,31}$')
  content_hash       CHAR(64) NOT NULL                      -- hash of the chunk text that was extracted
  extractor_version  TEXT     NOT NULL
  status             TEXT     NOT NULL  CHECK (status IN ('extracted','failed','skipped_no_access','skipped_short'))
  failure_code       TEXT                                   -- an ERROR_CODE, never text
  entity_count       INT      NOT NULL DEFAULT 0
  relationship_count INT      NOT NULL DEFAULT 0
  ingested_at        TIMESTAMPTZ NOT NULL DEFAULT now()
  PRIMARY KEY (chunk_id, kg_env)
  INDEX (kg_env, status);  INDEX (extractor_version)
```
Why it would be needed: to select only new or changed chunks without scanning Neo4j, to remember failures and skips between runs, and to let a chunk
or document delete clean its state through the cascade. Rollback: `DROP TABLE kg_ingest_state` (the `downgrade`). It stores no text and no names.

**Decision (owner): option A. No migration now.** No `0012` or `0013` is created, the Alembic head stays at `0011`, the database schema is not
changed and the unused `kg_*` tables are not dropped. Revisit only if Phase C/D shows that a Postgres ingestion-state table is genuinely needed.

**Known environment issue (not a code issue).** This machine's database is stamped `alembic_version = 0012` and holds 12 unused, empty `kg_*` tables,
left by the `feature/rag-vector` branch's migration (commit `f40f44f`). This branch's head is `0011`, so `alembic upgrade head` on this machine fails
with "Can't locate revision 0012", and any future new revision chained from `0011` would conflict with that stamp until the database is reconciled.
Nothing in the KG code reads or writes those tables. Production databases are not affected (they never ran that migration). Left as is, on purpose.

## Claude approval (owner decision)

Claude extraction is approved for **exactly** these 12 chunks, masked text only: 17, 30, 48, 63, 83, 161, 173, 202, 222, 230, 234, 251
(`APPROVED_CLAUDE_CHUNKS` in `ingest_cli.py`; any other chunk id is refused with `CHUNK_NOT_APPROVED`). No full documents, no unmasked text, no user
queries are sent. Names and quotes are stored only in the local `extractions_local.json`. A different or larger sample needs a new approval.
Sequence: dry-run, then the quality report for the owner's review, and only after that review Neo4j is started and the same 12 chunks are written.

## Known risks

- Evidence quotes can contain a personal name that sits inside the quoted span (names cannot be found by pattern). Quotes are capped at 300 characters and
  identifiers are masked, but a name may still appear. The chunk text itself stays in Postgres. Review `extractions_local.json` before a wider run.
- Sending masked chunk text to Anthropic contradicts `docs/rag-pipeline-plan.md` ("no data leaves the PC"); the owner approved it for the sample.
- Aliases and fuzzy rules are a seed. Cross-run resolution against entities already in the graph is not done in Phase B (same-run only).
- Entity `language` is computed from this run's mentions; a later run with different mentions can change it.
- Only Claude extraction exists; there is no offline extractor.
