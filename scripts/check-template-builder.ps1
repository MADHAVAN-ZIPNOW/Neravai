# One command to check the Template Builder before a merge: backend tests (including the accuracy benchmark with injected
# ground truth) in a throwaway container with no network, then the frontend type check. Exits non-zero on any failure.
# Usage (from the repo root):  powershell -File scripts\check-template-builder.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$env:MSYS_NO_PATHCONV = "1"

Write-Host "1/2 backend tests + accuracy benchmark"
docker run --rm --network none -v "${root}\backend:/app:ro" -w /app -e PYTHONDONTWRITEBYTECODE=1 lawyer-ai-backend:dev `
    python -m pytest tests/petition -q -p no:cacheprovider --ignore=tests/petition/builder/e2e_scratch_db.py
if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: backend tests"; exit 1 }

Write-Host "2/2 frontend type check"
Push-Location "$root\frontend"
npx tsc --noEmit
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { Write-Host "FAILED: frontend type check"; exit 1 }

Write-Host "ALL CHECKS PASSED"
