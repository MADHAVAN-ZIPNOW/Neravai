# Watches origin/main and redeploys the live Docker stack whenever main gets new commits.
# Uses its own clone (LiveDir) so your working folder and feature branch are never touched.
# Start it with deploy/install-auto-deploy.ps1 (runs at logon) or by hand. Log: <LiveDir>\.git\auto-deploy.log
# Result of the last deploy: <LiveDir>\.git\last-deploy.json
param(
    [Parameter(Mandatory)][string]$EnvFile,
    [string]$LiveDir = 'E:\MADHAVAN\DTEK\Devloper\projects\layerai\Lawyer AI\.live',
    [string]$RepoUrl = 'https://dteksoftware@dev.azure.com/dteksoftware/Lawyer%20AI/_git/Lawyer%20AI',
    [int]$IntervalSeconds = 60,
    [switch]$Once  # check and deploy one time, then exit
)
$ErrorActionPreference = 'Stop'

# Only one watcher at a time.
$lock = New-Object System.Threading.Mutex($false, 'Global\LawyerAIAutoDeploy')
if (-not $lock.WaitOne(0)) { Write-Host 'Auto-deploy is already running.'; exit 0 }

if (-not (Test-Path "$LiveDir\.git")) { git clone --branch main $RepoUrl $LiveDir; if ($LASTEXITCODE -ne 0) { throw 'Clone failed.' } }
$logFile = "$LiveDir\.git\auto-deploy.log"
$shaFile = "$LiveDir\.git\deployed-sha"
$failedFile = "$LiveDir\.git\failed-sha"      # survives a restart, so a broken commit is not retried until a new one lands
$statusFile = "$LiveDir\.git\last-deploy.json"

function Write-Log([string]$Message) { Add-Content $logFile "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $Message" }
function Read-Sha([string]$Path) { if (Test-Path $Path) { (Get-Content $Path).Trim() } else { '' } }
function Short([string]$Sha) { if ($Sha.Length -ge 7) { $Sha.Substring(0, 7) } else { $Sha } }

function Write-Status([string]$Result, [string]$Sha, [string]$Message) {
    # One small file anybody can read to see the last outcome (ok / failed / rolled_back), no log digging.
    @{ result = $Result; commit = $Sha; time = (Get-Date -Format 's'); message = $Message } | ConvertTo-Json | Set-Content $statusFile
}

function Invoke-Rollback([string]$GoodSha, [string]$BadSha) {
    # The new commit failed after the old containers may have been replaced: put the last good code back.
    # The database is not downgraded; migrations must stay compatible with the previous code for this to be safe.
    if (-not $GoodSha) { Write-Log 'No earlier good commit to roll back to.'; return $false }
    try {
        Write-Log "rolling back to $(Short $GoodSha)"
        git -C $LiveDir reset --hard $GoodSha --quiet
        & "$LiveDir\deploy\deploy-main.ps1" -EnvFile $EnvFile -PreviousSha $BadSha -Rollback *>> $logFile
        Write-Log "rolled back to $(Short $GoodSha) OK"
        return $true
    } catch {
        Write-Log "ROLLBACK FAILED: $($_.Exception.Message)"
        return $false
    }
}

function Invoke-DeployIfMainChanged {
    git -C $LiveDir fetch origin main --quiet
    if ($LASTEXITCODE -ne 0) { throw 'git fetch failed (offline or no credentials?)' }
    $remoteSha = (git -C $LiveDir rev-parse origin/main).Trim()
    $deployedSha = Read-Sha $shaFile
    if ($remoteSha -eq $deployedSha -or $remoteSha -eq (Read-Sha $failedFile)) { return }

    Write-Log "main changed: $(Short $deployedSha) -> $(Short $remoteSha); deploying"
    git -C $LiveDir reset --hard origin/main --quiet
    Push-Location $LiveDir
    try {
        & "$LiveDir\deploy\deploy-main.ps1" -EnvFile $EnvFile -PreviousSha $deployedSha *>> $logFile
        Set-Content $shaFile $remoteSha
        Remove-Item $failedFile -ErrorAction SilentlyContinue
        Write-Log "deployed $(Short $remoteSha) OK"
        Write-Status 'ok' $remoteSha 'deployed'
    } catch {
        $reason = $_.Exception.Message
        Set-Content $failedFile $remoteSha  # a new commit on main retries; the same broken one is not rebuilt every minute
        Write-Log "DEPLOY FAILED for $(Short $remoteSha): $reason"
        $rolledBack = Invoke-Rollback $deployedSha $remoteSha
        Write-Status ($(if ($rolledBack) { 'rolled_back' } else { 'failed' })) $remoteSha $reason
    } finally { Pop-Location }
}

Write-Log "auto-deploy started (every $IntervalSeconds s)"
do {
    try { Invoke-DeployIfMainChanged } catch { Write-Log "check failed: $($_.Exception.Message)" }
    if (-not $Once) { Start-Sleep -Seconds $IntervalSeconds }
} while (-not $Once)
