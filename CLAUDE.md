# Lawyer AI — rules for Claude

Applies to this repo only. Ignore the WeCare4U `CLAUDE.md` in the parent folder.
Structure: **Platform** rules apply to every module. Each pipeline has its own `## Module: <name>` section below. Add a new section for each new module and keep its rules inside it.

# Platform (all modules)

## Overview
Lawyer AI is a platform of modules on one stack, one API and one dashboard. Today only the Ingestion module exists. Search, RAG and chat are future modules: do not build them until asked, but keep the schema and API ready.
All data is confidential client case files, many in Tamil.

## Stack
FastAPI + Python workers, PostgreSQL + pgvector, Redis, RabbitMQ, React dashboard, Docker Compose. Secrets only in `.env`. No client text goes to any external service (models run locally).

## Machine layout (Windows)
- `F:\Lawyer Ai\data\{incoming,processing,processed,failed,quarantine}`, models in `storage\models`, raw zip in `layersdata\` (`extracted\` holds the unprocessed case files), Docker disk in `F:\docker`.
- Paths come from `.env`. Case files never go in the repo.
- Docker also runs another project (`elvarn-*`): never touch its containers, images or volumes.

## API and dashboard
- Login is required. Retry, delete, reprocess, review and upload need the `admin` role. The API refuses to start with an empty or default password.
- Dashboard: modules in the sidebar (add one registry entry per module), colourful page buttons, NO vertical scrolling anywhere (page with Prev/Next instead). The API contract is `docs/api-contract.md`.

## Working rules
- Git: work on `feature/*` branches. Commit only when asked, push only when told. Never commit `.env`, data or secrets.
- Ask before: deleting data, `docker prune`, pulling large images, sending data outside, and loading the remaining 3,255 case files (needs approval after the sample report).
- Check against the running system (API, database) before saying something works.
- Code: Python PEP8 with type hints, thin routers, database access in repositories. TypeScript strict, named exports, no `any`. Files about 250 lines or less. Kebab-case for TS files, snake_case for Python.
- Dev setup: `backend/app` and `backend/alembic` are mounted into the containers, so restart after edits; rebuild only for new dependencies.

# Module: Ingestion

## Scope
Automatic any-format document ingestion into pgvector (PDF, DOCX, DOC, images, XLSX, ...), with a live dashboard. Input is dropped into `data/incoming`.

## Choices
- OCR: Tesseract `eng+tam`. Embeddings: local `multilingual-e5-base`.
- No MinIO: originals stay in `data/processed` (or `quarantine` / `failed`).

## Approved decisions (treat as requirements)
1. Chunks: max 500 tokens (model reads 512), target 400-480, min 100, overlap up to 100 tokens on sentence boundaries, same section only, none for tables.
2. One job queue in v1; `STAGE_QUEUES_JSON` maps stages to queues so OCR and embedding can split later.
3. A new version replaces the old one only after the mandatory acceptance checks pass; re-runs of a live version write staged chunks and swap them in at the end.
4. Page review actions: Approve & Index, Reject, Re-OCR (400 or 600 dpi). Each re-runs from the first affected stage.
5. Legacy-Tamil gibberish: try OCR once, else `NEEDS_REVIEW`, never indexed. Uncertain tables: `TABLE_NEEDS_REVIEW`, excluded until the page is approved.
6. Status: `COMPLETED` only with zero warnings. A failed mandatory check means `FAILED` plus rollback (old version stays active). Warning-level issues mean `COMPLETED_WITH_WARNINGS`.
7. Every chunk row carries file-level and chunk-level metadata (JSONB `metadata`).
8. Duplicates: SHA-256 of the file and a hash of the normalised text (a `.pdf` and `.docx` with the same text are embedded once). Version key = folder + file stem + file type.

## Pipeline: never remove or reorder stages
Detect, Validate, Normalise, Duplicate check, Version check, Job, Extract, OCR, OCR quality, Clean, Layout and tables, Structure, Paragraph grouping, Chunk, Chunk quality, Embed, Index, Version cleanup, Acceptance tests, Complete.
Each stage writes a `job_events` row; every failure writes `processing_errors`; no silent failures.

# Module: Template Builder

## Scope
Turns one uploaded petition (PDF or DOCX) into a draft petition template with every case-specific fact removed, then lets a lawyer save it as a new template, variant or version and approve it. Separate from Ingestion: no ingestion job, queue or table is used. Code: `backend/app/petition/builder/` (engine), `services/build_service.py`, `build_save.py`, `catalog_service.py`, `api/template_builds.py`; screens in `frontend/src/modules/template-builder`. Details: `docs/template-builder.md`.

## Rules
- Rules and checks do the work; the local model (qwen2.5:7b) only settles doubtful sentences, after facts are masked. Never ask a model to rewrite or generate template text.
- When unsure, treat text as case story (remove it). Wrongly keeping a client's fact is the worst failure.
- A build is saved as `draft` by default; only an admin can approve it, or use **Publish** (save + approve in one step) for an upload that is not the same as a stored template. An identical upload is never stored (delete it). A failed check blocks saving and publishing.
- No client text in logs, reports or the database: only ids, stages, counts, fact types and variable names. The uploaded file is deleted when the build is saved or discarded.
- Reuse the divorce template's variable names (`builder/vocabulary.py`). A variant is one `template_name`; versions are numbered under it.
- Test with made-up petitions only (`tests/petition/builder/sample_petitions.py`). Never read real case files to test this module without asking.

# Future modules
Add a `# Module: <name>` section here for each new pipeline (its own scope, choices, decisions and stages).
