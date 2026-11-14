# Registers the auto-deploy watcher as a Windows scheduled task that starts when you log in (restarts if it stops).
# Run once:  powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1
# Remove:    powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1 -Remove
param(
    [string]$EnvFile = (Join-Path (Split-Path $PSScriptRoot) '.env'),  # your real .env in the dev folder
    [switch]$Remove
)
$taskName = 'LawyerAI-AutoDeploy'

if ($Remove) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false; Write-Host 'Removed.'; return }
if (-not (Test-Path $EnvFile)) { throw "Env file not found: $EnvFile" }

$script = Join-Path $PSScriptRoot 'auto-deploy.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -EnvFile `"$EnvFile`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed and started '$taskName'. It now runs every time you log in."
