# Team setup: run it, branch it, share it

Copy the commands from here. Windows, Docker Desktop (give Docker at least 8 GB RAM and about 15 GB free disk).

## 1. Get the code and make your own branch
```
git clone https://dteksoftware@dev.azure.com/dteksoftware/Lawyer%20AI/_git/Lawyer%20AI
cd "Lawyer AI"
git checkout feature/pdf-ingestion-setup
git checkout -b feature/<yourname>-<topic>
```
Work only on your branch. Commit often, push your branch, open a pull request. Never commit `.env`, case files or passwords.

## 2. Configure (once)
```
copy .env.example .env
```
Open `.env` and set:
- every `change-me` to a real password (Postgres, RabbitMQ, `DASHBOARD_PASSWORD`),
- `DATA_DIR` = a folder on your PC for files (for example `D:\lawyer-ai\data`),
- `MODELS_DIR` = a folder for the downloaded AI model (for example `D:\lawyer-ai\models`).

Create those two folders first.

## 3. Start everything
```
docker compose up -d --build
docker compose run --rm --no-deps api alembic upgrade head
```
The first build downloads about 3 GB (about 30 minutes). The first file also downloads the embedding model (about 1 GB, one time).

Open the dashboard: http://localhost:5173 (login `admin` and your `DASHBOARD_PASSWORD`).

## 4. Try it
Dashboard, Upload page: drop a file. Or copy files into `<DATA_DIR>\incoming`. Watch the Pipeline page, then open the document and its Chunks.

## 5. Share your own test link (Cloudflare tunnel)
Every PC runs its own tunnel, so a tester uploads to YOUR PC.
```
docker compose logs tunnel
```
Find the address that looks like `https://something.trycloudflare.com` and send it to the tester. It changes every time the tunnel restarts. Give the tester the `UPLOADER_USER` / `UPLOADER_PASSWORD` login (set both in `.env`), not the admin login. The uploader can view and upload only.
A permanent address needs a named tunnel (Cloudflare account and a domain); ask the lead for the token. Never share one tunnel token between two PCs: visitors would be split across different data.

## 6. Everyday commands
| Do this | Command |
|---|---|
| See what is running | `docker compose ps` |
| Stop processing files | `docker compose stop worker watcher` |
| Start processing again | `docker compose up -d worker watcher` |
| Read a service log | `docker compose logs worker` (or `watcher`, `api`) |
| Restart after a code edit | `docker compose restart api worker watcher` |
| Run the tests | `docker compose run --rm --no-deps api python -m pytest tests -q` |
| New database change | add a numbered file in `backend/alembic/versions`, then run the `alembic upgrade head` command above |

`backend/app` and `backend/alembic` are mounted into the containers, so after a code edit you only restart. Rebuild (`--build`) only when `requirements.txt` changes.

## 7. Rules (short)
- Read `CLAUDE.md` first: the approved decisions and the pipeline order. Do not remove or reorder stages.
- Ask before deleting data or running a big load of files.
- Keep each pipeline module's rules in its own section of `CLAUDE.md`.
