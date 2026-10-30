# Lawyer AI — Document Ingestion System

Drop any document (PDF, DOCX, images, spreadsheets, ...) into a folder. The system validates it, extracts and OCRs text (English + Tamil), structures legal content, chunks it, embeds it and stores vectors in PostgreSQL (pgvector). A live dashboard shows every file moving through the pipeline.

Search, RAG and chat are out of scope for this module.

## How it works
`/data/incoming` → validate → normalise format → dedupe/version → extract → OCR → clean → layout/tables → legal structure → chunk → embed → pgvector → acceptance tests → `/data/processed`

Full rules, stages and standards: see [CLAUDE.md](CLAUDE.md).

## Folders (host)
```
F:\Lawyer Ai\data\incoming     drop files here
F:\Lawyer Ai\data\processing | processed | failed | quarantine
F:\Lawyer Ai\storage\minio
```

## Setup
1. Copy `.env.example` to `.env` and set real passwords.
2. `docker compose up -d` (compose file arrives with the first build step).
3. Dashboard: http://localhost:5173 · API: http://localhost:8000/docs

## Status
Foundation only: project rules, `.env.example`, `.gitignore`. Services are not built yet.
