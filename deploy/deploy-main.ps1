# Redeploys the Docker stack from the current folder (the live clone, already on main).
# Called by auto-deploy.ps1; safe to run by hand from the live clone. Never deletes volumes, data or other projects.
param([Parameter(Mandatory)][string]$EnvFile)
$ErrorActionPreference = 'Stop'

function Invoke-Step([string]$Title, [scriptblock]$Action) {
    Write-Host "=== $Title"
    # Docker prints normal progress on stderr; PowerShell must not treat that as an error. Only the exit code counts.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $Action 2>&1 | ForEach-Object { Write-Host "$_" }
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($exitCode -ne 0) { throw "Step failed ($exitCode): $Title" }
}

if (-not (Test-Path $EnvFile)) { throw "Env file not found: $EnvFile" }
Copy-Item $EnvFile ./.env -Force  # .env is never in git; secrets stay on this PC

Invoke-Step 'Build images and start changed containers' { docker compose up -d --build --remove-orphans }
Invoke-Step 'Apply database migrations' { docker compose run --rm --no-deps api alembic upgrade head }
Invoke-Step 'Restart code containers so they load the new code' {
    docker compose restart api worker worker-ocr worker-embed worker-index watcher
}

# Verify against the live API, not the docker exit code (the API needs a moment to boot).
Write-Host '=== Health check'
$healthy = $false
foreach ($attempt in 1..20) {
    try {
        $response = Invoke-WebRequest -Uri 'http://localhost:8000/api/health' -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -eq 200) { $healthy = $true; break }
    } catch { }
    Start-Sleep -Seconds 6
}
if (-not $healthy) { throw 'API did not become healthy within 2 minutes.' }
Write-Host 'Deploy finished: API healthy.'
