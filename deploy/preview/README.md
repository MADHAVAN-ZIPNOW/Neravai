# Preview stack for feature/template-preview

Separate copy of the app that runs this branch's code. It never touches the live stack (project `lawyer-ai`,
ports 5173 / 8000 / 5433). Own database and storage; nothing is built or pulled (it reuses the local images).

- Open: http://localhost:5373   login: `admin` / `preview-login-2026` (localhost only)
- API: http://localhost:8100   database: localhost:5544 (user `lawyer`)
- Start: `docker compose up -d`   Stop: `docker compose stop`   Remove containers: `docker compose down`
- Wipe the preview's own data too (asks nothing, only affects this preview): `docker compose down -v`
- Code is mounted from the repo root `../..` (backend/app, backend/alembic, frontend/src): after a backend edit run
  `docker compose restart api`; frontend edits reload by themselves.
- The build uses the Ollama on this PC (qwen2.5:7b) if it is running; the first build can wait about a minute while it loads.
