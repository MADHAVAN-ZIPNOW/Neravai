# Watches origin/main and redeploys the live Docker stack whenever main gets new commits.
# Uses its own clone (LiveDir) so your working folder and feature branch are never touched.
# Start it with deploy/install-auto-deploy.ps1 (runs at logon) or by hand. Log: <LiveDir>\.git\auto-deploy.log
param(
    [Parameter(Mandatory)][string]$EnvFile,
    [string]$LiveDir = 'E:\MADHAVAN\DTEK\Devloper\projects\layerai\Lawyer AI live',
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

function Write-Log([string]$Message) { Add-Content $logFile "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $Message" }

function Invoke-DeployIfMainChanged([ref]$FailedSha) {
    git -C $LiveDir fetch origin main --quiet
    if ($LASTEXITCODE -ne 0) { throw 'git fetch failed (offline or no credentials?)' }
    $remoteSha = (git -C $LiveDir rev-parse origin/main).Trim()
    $deployedSha = if (Test-Path $shaFile) { (Get-Content $shaFile).Trim() } else { '' }
    if ($remoteSha -eq $deployedSha -or $remoteSha -eq $FailedSha.Value) { return }

    Write-Log "main changed: $($deployedSha.Substring(0, [Math]::Min(7, $deployedSha.Length))) -> $($remoteSha.Substring(0, 7)); deploying"
    git -C $LiveDir reset --hard origin/main --quiet
    Push-Location $LiveDir
    try {
        & "$LiveDir\deploy\deploy-main.ps1" -EnvFile $EnvFile *>&1 | ForEach-Object { Add-Content $logFile "$_" }  # plain text log, not UTF-16
        Set-Content $shaFile $remoteSha
        Write-Log "deployed $($remoteSha.Substring(0, 7)) OK"
    } catch {
        $FailedSha.Value = $remoteSha  # do not rebuild the same broken commit every minute; a new commit retries
        Write-Log "DEPLOY FAILED for $($remoteSha.Substring(0, 7)): $($_.Exception.Message)"
    } finally { Pop-Location }
}

$failedSha = ''
Write-Log "auto-deploy started (every $IntervalSeconds s)"
do {
    try { Invoke-DeployIfMainChanged ([ref]$failedSha) } catch { Write-Log "check failed: $($_.Exception.Message)" }
    if (-not $Once) { Start-Sleep -Seconds $IntervalSeconds }
} while (-not $Once)
