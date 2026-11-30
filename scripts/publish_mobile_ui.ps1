<#
  Publishes the Neravai app's screens (the web/ folder of the "Lawyer AI Mobile" repo) so every installed app shows them at once.
  No APK and no server restart: the API serves DATA_DIR\mobile\ui as /api/mobile/ui/.

  Usage:  .\scripts\publish_mobile_ui.ps1                       (uses ..\Lawyer AI Mobile\web)
          .\scripts\publish_mobile_ui.ps1 -Source "D:\path\web"
#>
param([string] $Source = (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) "Lawyer AI Mobile\web"))
$ErrorActionPreference = "Stop"
if (-not (Test-Path (Join-Path $Source "index.html"))) { throw "index.html not found in $Source" }
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
$dataDir = (Select-String -Path $envFile -Pattern '^DATA_DIR=(.+)$').Matches[0].Groups[1].Value.Trim()
$target = Join-Path $dataDir "mobile\ui"
New-Item -ItemType Directory -Force $target | Out-Null
robocopy $Source $target /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
Write-Host "Published the app screens to $target"
