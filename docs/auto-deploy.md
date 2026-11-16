# Auto-deploy on merge to main (local, no Azure agent)

A small watcher on this PC checks `origin/main` every minute. When `main` has new commits it pulls them into a
separate clone, tests and builds the new version, switches the Docker stack over and checks it is healthy.
It starts by itself when you log in, so it works whenever the PC is on.

Flow: `feature/*` -> PR into `development` -> PR into `main` -> within about a minute the live site updates.
Only a merge into `main` deploys. A push to any other branch deploys nothing.

## Files
- `C:\Users\HP\LawyerAI-AutoDeploy\bootstrap.ps1` (outside the repo): started at logon by the scheduled task
  `LawyerAI-AutoDeploy`. Keeps the live clone on `main` and starts the watcher. Log: `bootstrap.log` in that folder.
- `deploy/auto-deploy.ps1`: the watcher (fetch, compare, deploy, roll back on failure, log, status file).
- `deploy/deploy-main.ps1`: one deploy (steps below).
- `deploy/install-auto-deploy.ps1`: registers the scheduled task on another PC.
- `.env`: never in git; copied from the dev folder into the live clone at every deploy.
- In the live clone `Lawyer AI\.live\.git\`: `deployed-sha` (what is live), `failed-sha` (a commit that failed, not
  retried), `last-deploy.json` (result of the last deploy: `ok`, `failed` or `rolled_back`), `auto-deploy.log`.

## One deploy, in order
Everything that can fail happens BEFORE the running containers are switched, so a bad commit leaves the old version serving.
1. Copy `.env` into the live clone.
2. `docker compose build` (running containers untouched).
3. Backend tests (`tests/petition`) in a throwaway container from the new image. A failure stops the deploy.
4. Make sure `postgres`, `redis`, `rabbitmq` are up.
5. If the deploy adds a file under `backend/alembic/versions`: database backup (`pg_dump -Fc`) to
   `<DATA_DIR>\db-backups\` (the newest 7 are kept; the database is about 600 MB).
6. `alembic upgrade head` with the new image while the old containers still serve.
7. `docker compose up -d --remove-orphans`, then restart api, workers and watcher so they load the new code.
8. Health check: `http://localhost:8000/health` must answer 200 three times in a row (up to 3 minutes).
9. Success: the commit id is written to `deployed-sha`. Failure: the commit id is written to `failed-sha`, the last good
   commit is redeployed (code only, the database is not downgraded) and the status is `rolled_back`.

## Things to know
- Your dev folder and feature branch are never touched. The live site always runs the live clone (`main`).
- Running `docker compose up` in the dev folder points the stack at your feature branch; the watcher only
  redeploys when `main` changes again (or delete `deployed-sha` in the live clone to force a redeploy).
- A failed commit is not retried until a NEW commit lands on `main` (also after a restart: `failed-sha` is a file).
- Keep migrations compatible with the previous code (add columns, do not rename or drop in the same release), because
  a rollback restores the old code but not the old database. The backup is for real emergencies.
- If the test gate blocks a deploy because of a test that only fails on this PC, create the empty file
  `<live clone>\.git\skip-deploy-tests` to switch the gate off, and fix the test.
- Needs Docker running and the git credentials already saved on this PC (it uses your normal login).
- Nothing is deleted: no `down -v`, no prune, `elvarn-*` containers are untouched.
- Manual rollback: revert the merge on `main`; the watcher deploys the reverted code.
- To see what happened: read `last-deploy.json`, then `auto-deploy.log`.

## Install on another PC (once)
`powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1`
The first run clones `main` into `...\Lawyer AI\.live` and deploys it (this recreates the containers from that folder;
database and storage volumes are kept). Remove with `-Remove`.
