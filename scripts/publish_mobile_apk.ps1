<#
  Publishes a new Android app version so every installed app shows "Update available" and updates itself.

  Usage (from the Lawyer AI folder):
    .\scripts\publish_mobile_apk.ps1 -Apk D:\Lawyer-AI-Mobile.apk -VersionName 1.1.1 -VersionCode 3 -Notes "What is new"
    Add -Mandatory to stop users from skipping it.

  The version name and code MUST be the ones the APK was built with (app.json: version and android.versionCode); the code must be higher
  than the one already installed. The API serves what is in DATA_DIR\mobile at once: no restart.
#>
param(
  [Parameter(Mandatory = $true)] [string] $Apk,
  [Parameter(Mandatory = $true)] [string] $VersionName,
  [Parameter(Mandatory = $true)] [int] $VersionCode,
  [string] $Notes = "",
  [switch] $Mandatory
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Apk)) { throw "APK not found: $Apk" }
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
$dataDir = (Select-String -Path $envFile -Pattern '^DATA_DIR=(.+)$').Matches[0].Groups[1].Value.Trim()
$target = Join-Path $dataDir "mobile"
New-Item -ItemType Directory -Force $target | Out-Null
Copy-Item $Apk (Join-Path $target "app.apk") -Force
$manifest = [ordered]@{ versionName = $VersionName; versionCode = $VersionCode; notes = $Notes; mandatory = [bool]$Mandatory }
$manifest | ConvertTo-Json | Set-Content -Path (Join-Path $target "latest.json") -Encoding UTF8
Write-Host "Published $VersionName (build $VersionCode) to $target"
