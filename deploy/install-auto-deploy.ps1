# Registers the auto-deploy watcher as a Windows scheduled task that starts when you log in (restarts if it stops).
# Run once, AFTER the deploy scripts are on main:
#   powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1
# Remove:  powershell -ExecutionPolicy Bypass -File deploy\install-auto-deploy.ps1 -Remove
param(
    [string]$EnvFile = (Join-Path (Split-Path $PSScriptRoot) '.env'),  # your real .env in the dev folder
    [string]$LiveDir = 'E:\MADHAVAN\DTEK\Devloper\projects\layerai\Lawyer AI\.live',
    [string]$RepoUrl = 'https://dteksoftware@dev.azure.com/dteksoftware/Lawyer%20AI/_git/Lawyer%20AI',
    [switch]$Remove
)
$taskName = 'LawyerAI-AutoDeploy'

if ($Remove) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false; Write-Host 'Removed.'; return }
if (-not (Test-Path $EnvFile)) { throw "Env file not found: $EnvFile" }

# The task runs the watcher from the live clone of main, so it keeps working whatever branch the dev folder is on.
if (-not (Test-Path "$LiveDir\.git")) {
    git clone --branch main $RepoUrl $LiveDir
    if ($LASTEXITCODE -ne 0) { throw 'Clone failed.' }
}
git -C $LiveDir fetch origin main --quiet
git -C $LiveDir reset --hard origin/main --quiet  # the live clone only ever mirrors main
$script = "$LiveDir\deploy\auto-deploy.ps1"
if (-not (Test-Path $script)) { throw 'main does not contain the deploy scripts yet: merge the PR into main first.' }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument (
    "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -EnvFile `"$EnvFile`" -LiveDir `"$LiveDir`"")
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed and started '$taskName'. It now runs every time you log in."
