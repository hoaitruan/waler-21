<#
.SYNOPSIS
  Rebuild SnapText completely offline from an SSD backup folder.
#>
param(
    [switch]$OnlineFallback
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

Write-Host "=== SnapText Offline Rebuild ($Root) ===" -ForegroundColor Cyan
$Wheelhouse = Join-Path $Root 'wheelhouse'
if (-not (Test-Path $Wheelhouse) -and -not $OnlineFallback) {
    throw "Offline wheelhouse not found at $Wheelhouse. Run scripts/backup.ps1 on the source machine or pass -OnlineFallback."
}

& (Join-Path $PSScriptRoot 'setup.ps1') -Offline:(-not $OnlineFallback)
