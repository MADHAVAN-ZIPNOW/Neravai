# Redeploys the Docker stack from the current folder (the live clone, already on main).
# Called by auto-deploy.ps1; safe to run by hand from the live clone. Never deletes volumes, data or other projects.
# Order matters: everything that can fail (build, tests, migration) happens BEFORE the running containers are switched,
# so a bad commit leaves the old version serving instead of a half-updated site.
param(
    [Parameter(Mandatory)][string]$EnvFile,
    [string]$PreviousSha = '',   # the commit that is live now; used to see whether this deploy brings a migration
    [switch]$Rollback            # redeploy the last good commit: no tests, no backup, no migration
)
$ErrorActionPreference = 'Stop'

function Invoke-Step([string]$Title, [scriptblock]$Action) {
    Write-Host "=== $Title"
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "Step failed ($LASTEXITCODE): $Title" }
}

function Get-EnvValue([string]$Name) {
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -First 1
    if (-not $line) { return '' }
    return ($line -replace "^\s*$Name\s*=\s*", '').Trim().Trim('"')
}

function Test-HasNewMigration {
    if (-not $PreviousSha) { return $false }
    $changed = git diff --name-only $PreviousSha HEAD -- backend/alembic/versions 2>$null
    return [bool]$changed
}

function Backup-Database {
    # Only when this deploy changes the schema: a copy to go back to if a migration goes wrong. Keeps the newest 7.
    $dataDir = Get-EnvValue 'DATA_DIR'
    if (-not $dataDir) { Write-Host 'DATA_DIR not set: backup skipped'; return }
    $dir = Join-Path $dataDir 'db-backups'
    New-Item -ItemType Directory -Force $dir | Out-Null
    $file = Join-Path $dir ("lawyerai-{0}.dump" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/deploy-backup.dump'
    if ($LASTEXITCODE -ne 0) { throw 'Database backup failed: deploy stopped before any change.' }
    docker compose cp postgres:/tmp/deploy-backup.dump $file
    if ($LASTEXITCODE -ne 0) { throw 'Could not copy the database backup out of the container.' }
    docker compose exec -T postgres rm -f /tmp/deploy-backup.dump
    Get-ChildItem $dir -Filter 'lawyerai-*.dump' | Sort-Object LastWriteTime -Descending | Select-Object -Skip 7 | Remove-Item -Force
    Write-Host "Backup written: $file"
}

function Test-ApiHealthy([int]$InARow = 3) {
    # Three good answers in a row, so an API that boots and then crashes is not counted as healthy.
    $good = 0
    foreach ($attempt in 1..30) {
        try {
            $response = Invoke-WebRequest -Uri 'http://localhost:8000/health' -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) { $good++ } else { $good = 0 }
        } catch { $good = 0 }
        if ($good -ge $InARow) { return $true }
        Start-Sleep -Seconds 6
    }
    return $false
}

if (-not (Test-Path $EnvFile)) { throw "Env file not found: $EnvFile" }
Copy-Item $EnvFile ./.env -Force  # .env is never in git; secrets stay on this PC

Invoke-Step 'Build images (the running containers are not touched yet)' { docker compose build }

if (-not $Rollback) {
    # Backend tests run in a throwaway container from the new image, offline. A failure stops the deploy; the old
    # version keeps serving. Create the file <live clone>\.git\skip-deploy-tests to switch this gate off.
    if (Test-Path '.git\skip-deploy-tests') { Write-Host '=== Tests skipped (skip-deploy-tests file present)' }
    else {
        Invoke-Step 'Backend tests on the new build' {
            docker compose run --rm --no-deps api python -m pytest tests/petition -q -p no:cacheprovider `
                --ignore=tests/petition/builder/e2e_scratch_db.py
        }
    }
    Invoke-Step 'Make sure the database and queues are up' { docker compose up -d --wait postgres redis rabbitmq }
    if (Test-HasNewMigration) { Backup-Database } else { Write-Host '=== No new migration: backup skipped' }
    Invoke-Step 'Apply database migrations (new image, old containers still serving)' {
        docker compose run --rm --no-deps api alembic upgrade head
    }
}

Invoke-Step 'Switch to the new containers' { docker compose up -d --remove-orphans }
Invoke-Step 'Restart code containers so they load the new code' {
    docker compose restart api worker worker-ocr worker-embed worker-index watcher
}

# Verify against the live API, not the docker exit code.
Write-Host '=== Health check'
if (-not (Test-ApiHealthy)) { throw 'API did not become healthy within 3 minutes.' }
Write-Host 'Deploy finished: API healthy.'
