# Knowledge graph (KG): Phase A foundation

Status: **EXPERIMENTAL / NOT READY.** Phase A only builds the base. It ingests nothing, searches nothing and does not touch RAG.
With every KG flag off (the default) the application behaves exactly as it did before.

## What exists

| Part | File |
|---|---|
| Settings and feature flags | `backend/app/kg/settings.py` |
| Access metadata (built on `AccessScope`) | `backend/app/kg/access.py` |
| Neo4j connection settings and driver | `backend/app/kg/graphstore/config.py`, `driver.py` |
| Versioned schema definition | `backend/app/kg/graphstore/schema.py` |
| Health check | `backend/app/kg/health.py` |
| Neo4j service (profile `kg`, stopped by default) | `docker-compose.yml` |

Nothing in `app/rag`, `app/search`, `app/api`, `app/services`, `app/pipeline` or `app/workers` imports the KG. `kg` is not in `KNOWN_METHODS`.
`tests/test_kg_foundation_off.py` enforces this.

## Feature flags (all default OFF)

| Variable | Default | Meaning |
|---|---|---|
| `KG_ENABLED` | `0` | RAG may use the graph as a secondary evidence source. Not wired in yet (Phase D). |
| `KG_GRAPH_ENABLED` | `0` | The graph may be written to (ingestion). Not wired in yet (Phase B). |
| `KG_ENV` | `dev` | Stamped on every node and relationship (see "Dev isolation"). |
| `NEO4J_URI` | `bolt://localhost:7687` | Use `bolt://neo4j:7687` from inside Docker. No credentials inside the URI. |
| `NEO4J_USER` / `NEO4J_PASSWORD` | `neo4j` / empty | The password lives only in `.env` (git-ignored) and is never logged or returned. |
| `NEO4J_DATABASE` | `neo4j` | Community edition has one user database. |

Search settings, validated now and used in Phases C and D: `KG_TIMEOUT_MS` (1500), `KG_MAX_DEPTH` (1, at most 2), `KG_MAX_CHUNKS` (5),
`KG_MAX_KG_ONLY_CHUNKS` (1), `KG_MIN_CONFIDENCE` (0.7), `KG_FUSION_WEIGHT` (0.2), `KG_BREAKER_FAILURES` (3), `KG_BREAKER_RESET_SECONDS` (30).
An invalid value raises one error naming every bad variable (never a secret).

## Starting Neo4j (on purpose, dev only)

Neo4j is **not** started by `docker compose up`. It has the profile `kg`:

```
docker compose --profile kg up -d neo4j     # needs NEO4J_PASSWORD (8+ characters) in .env
docker compose --profile kg stop neo4j
```

Ports 7474 (browser) and 7687 (bolt) are bound to this PC only. The service has its own volumes (`neo4j_kg_dev_data`, `neo4j_kg_dev_logs`),
a 2 GB memory limit, `restart: "no"`, and nothing depends on it, so a Neo4j outage cannot affect RAG or ingestion.

### Dev isolation

Community edition cannot create a second user database. Dev data is kept apart by (1) a dedicated container and volumes, and (2) the
`kg_env` property on every node and relationship. Never point `NEO4J_URI` at a production graph from a dev environment.

## Health check

```
python -m app.kg.health            # configuration only: opens NO connection
python -m app.kg.health --probe    # also tests the connection to an already running Neo4j
```

The report holds flags, names and short error codes only (`GRAPH_NOT_CONFIGURED`, `GRAPH_UNAVAILABLE`, `GRAPH_AUTH_FAILED`,
`GRAPH_DRIVER_MISSING`, `KG_SETTINGS_INVALID`). It never contains the password, the URI or driver error text.

## Access metadata (existing `AccessScope`, no fake tenancy)

The `:Chunk` node and every relationship (the evidence edges) carry: `document_id`, `folder_path`, `case_numbers`, a derived `access_scope`
label, `kg_env`, and the nullable `workspace_id` / `tenant_id`. **Shared `:Entity` and `:Document` nodes carry none of these** (changed in Phase B: a
statute or court is mentioned by many documents, so it is reachable only through an evidence edge whose chunk passes the filter; see `kg-phase-b.md`).

- **Decisions** use the existing `AccessScope` only: `KgAccess.allows(scope)` calls `AccessScope.allows`; `access_cypher(scope)` mirrors
  `access_sql`. `workspace_id` and `tenant_id` are reserved for the future and never used in a decision.
- **Fail closed:** missing or malformed metadata raises `KgAccessError` at write time and is dropped at read time (`filter_allowed`);
  no scope means denied (in the search SQL `None` means "unrestricted"; in the graph it never does).
- **Before and after traversal:** `access_cypher` filters before the graph is walked, `filter_allowed` again on what comes back, and the
  existing `FusionStage` re-checks every chunk in Postgres (Phase D). All three are needed: the last one alone could not stop the graph
  from revealing metadata about a document the user cannot see.
- `access_scope` is an audit label (`folder:<path>`, `case:<number>`, `document:<id>`), not read back for decisions.
- Cypher values travel only as parameters; the alias is checked to be a plain identifier.

## Schema (version 1)

Labels: `Entity` (base for every extracted thing) plus `LegalConcept`, `Statute`, `Section`, `Case`, `Court`, `Jurisdiction`, `Amendment`,
`Definition`, `Party`, `Date`, `Topic`; anchors `Document` and `Chunk`. A `:Chunk` node holds ids and access metadata only: chunk text stays
in PostgreSQL.

Relationships: `MENTIONED_IN`, `DEFINED_BY`, `HAS_SECTION`, `CITED_BY`, `INTERPRETS`, `DECIDED`, `GOVERNS`, `CONTAINS`, `AMENDS`, `DEFINED_IN`,
`COVERED_BY`, `SUPPORTS`, `CONFLICTS_WITH`, each allowed only between the label pairs in `ALLOWED_RELATIONSHIPS`.

Constraints: uniqueness on `Entity.id`, `Chunk.id`, `Document.id`. Indexes: workspace, tenant, canonical name, language, status, effective
dates, `kg_env`, `document_id`, `folder_path`, and `document_id` / `kg_env` / `status` on every relationship type. Statements are idempotent
(`IF NOT EXISTS`) and every name comes from a closed whitelist. `schema_fingerprint()` changes whenever the schema changes.
Community edition has no existence constraints, so required properties are checked in Python when data is written (Phase B).
Nothing runs the schema in Phase A.

## Migration decision

**No Postgres migration in Phase A; the Alembic head stays at `0011`.** The migration `0012_knowledge_graph` from commit `f40f44f`
(`feature/rag-vector`) is deliberately **not** ported: it builds ~685 lines of Postgres KG tables that its own commit message says "stay empty
and unused", and it would add foreign keys and cascades onto `documents` and `document_chunks`. Its numbering also assumes the `rag-vector`
chain, where `0011` is a different migration. In Phase B, if incremental ingestion genuinely needs tracking in Postgres, a new small `0012`
chained from `0011` will be designed and shown for approval before it is written.

## Tests

```
docker compose run --rm --no-deps -e DASHBOARD_PASSWORD=test-password-not-default \
  -v "<repo>/backend/tests:/app/tests" api python -m pytest tests/test_kg_*.py -q
```

All KG tests use a fake Neo4j driver (`tests/fake_neo4j.py`, ported from `f40f44f`); none needs Neo4j or Postgres.

## Known risks and open items

- Access metadata requires a `folder_path` or a case number on the chunk. Real chunks without either will be refused in Phase B; this needs
  checking against real data.
- Shared entity nodes (for example a statute cited in many documents) cannot carry one document's access. Phase B must decide how they are
  exposed (proposal: never return an entity on its own, only through a relationship or chunk that passes the access filter).
- Extraction quality and speed from `f40f44f` (Qwen on CPU, ~167 s per chunk, quality judged not good enough) are open for Phase B.
- Neo4j Community licence and production use are undecided.
- Two existing tests (`test_quality_security`, `test_rag_service`) already fail on `b53c9f4` because the answer JSON gained an `opinion`
  field that they do not expect. Not related to the KG.
