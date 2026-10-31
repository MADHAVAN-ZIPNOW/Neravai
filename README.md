# Lawyer AI

A platform of modules for legal documents. Today: the **Ingestion** module. Drop any document (PDF, DOCX, images, spreadsheets, ...) into a folder or upload it in the dashboard. The system checks it, reads and OCRs the text (English and Tamil), splits it into chunks, embeds them locally and stores the vectors in PostgreSQL (pgvector). A live dashboard shows every file moving through the pipeline.

Search, RAG and chat are future modules.

## How it works
`incoming` -> validate -> convert -> duplicate and version check -> extract -> OCR -> clean -> tables and layout -> legal structure -> chunk -> embed -> pgvector -> acceptance tests -> `processed`

## Run it
See **[docs/team-setup.md](docs/team-setup.md)** for the copy-paste setup, branching, sharing a test link, and everyday commands.

Quick version: copy `.env.example` to `.env`, set passwords and folders, then `docker compose up -d --build`. Dashboard: http://localhost:5173 · API docs: http://localhost:8000/docs

## More
- Rules and approved decisions: [CLAUDE.md](CLAUDE.md)
- Dashboard and API contract: [docs/api-contract.md](docs/api-contract.md)
