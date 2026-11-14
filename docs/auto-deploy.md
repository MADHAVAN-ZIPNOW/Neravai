# Auto-deploy on push to main (local, no Azure agent)

A small watcher on this PC checks `origin/main` every minute. When `main` has new commits it pulls them into a
separate clone, rebuilds and restarts the Docker stack, and the ngrok link serves the new code.
It starts by itself when you log in, so it works whenever the PC is on.

Flow: `feature/*` -> PR into `development` -> PR into `main` -> within about a minute the live site updates.

## Files
- `deploy/auto-deploy.ps1`: the watcher (fetch, compare, deploy, log).
- `deploy/deploy-main.ps1`: one deploy: copy `.env`, `docker compose up -d --build`, `alembic upgrade head`,
  restart api/workers, then check `http://localhost:8000/api/health`.
- `deploy/install-auto-deploy.ps1`: registers the watcher as the scheduled task `LawyerAI-AutoDeploy` (at logon).

## Already installed on the deploy PC
The scheduled task `LawyerAI-AutoDeploy` runs `C:\Users\HP\LawyerAI-AutoDeploy\bootstrap.ps1` at every logon (outside
the repo). It keeps the live clone on `main` and starts `deploy/auto-deploy.ps1` as soon as `main` has it, so nobody
has to run an installer after a merge. Its log: `C:\Users\HP\LawyerAI-AutoDeploy\bootstrap.log`.

## Install on another PC (once)
`powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1`
The first run clones `main` into `...\Lawyer AI live` and deploys it (this recreates the containers from that folder;
database and storage volumes are kept). Remove with `-Remove`.

## Things to know
- Your dev folder and feature branch are never touched. The live site always runs the live clone (`main`).
- Running `docker compose up` in the dev folder points the stack at your feature branch; the watcher only
  redeploys when `main` changes again (or delete `<live clone>\.git\deployed-sha` to force a redeploy).
- A failed deploy is logged and not retried until a new commit lands on `main`. Log: `<live clone>\.git\auto-deploy.log`.
- Needs Docker running and the git credentials already saved on this PC (it uses your normal login).
- Nothing is deleted: no `down -v`, no prune, `elvarn-*` containers are untouched.
- Roll back: revert the merge on `main`; the watcher deploys the reverted code.
