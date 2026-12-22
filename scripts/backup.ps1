<#
.SYNOPSIS
  Back up SnapText as a self-contained portable folder to an external SSD.
  Populates ./wheelhouse for offline rebuilds and excludes .venv, caches, and secrets.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$To,
    [switch]$SkipWheelhouse,
    [switch]$DryRun,
    [switch]$Dev
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

Write-Host "=== SnapText Portable Backup ===" -ForegroundColor Cyan
Write-Host "Source      : $Root"
Write-Host "Destination : $To"

# 1. Populate ./wheelhouse so the SSD copy can rebuild with NO internet
if (-not $SkipWheelhouse) {
    $Wheelhouse = Join-Path $Root 'wheelhouse'
    if ($DryRun) {
        Write-Host "[DryRun] Would export locked dependencies into $Wheelhouse" -ForegroundColor Yellow
    } else {
        New-Item -ItemType Directory -Path $Wheelhouse -Force | Out-Null
        Write-Host "Exporting locked Python wheels to ./wheelhouse for offline rebuild..." -ForegroundColor Green
        $ReqTmp = Join-Path $env:TEMP 'snaptext-requirements.txt'
        $ExportArgs = if ($Dev) { @('--extra', 'dev', '--extra', 'bench') } else { @('--no-dev') }
        uv export --locked --no-hashes @ExportArgs -o $ReqTmp
        $Pip = Join-Path $Root '.venv\Scripts\pip.exe'
        if (-not (Test-Path $Pip)) {
            uv pip install pip
        }
        & (Join-Path $Root '.venv\Scripts\python.exe') -m pip download -r $ReqTmp -d $Wheelhouse --python-version 3.12 --only-binary=:all:
        Remove-Item $ReqTmp -ErrorAction SilentlyContinue
    }
}

# 2. Mirror folder excluding .venv, caches, build artifacts, and secrets
$ExcludeDirs = @('.venv', 'venv', '__pycache__', '.pytest_cache', '.ruff_cache', '.mypy_cache', 'build', 'dist', '.git')
$ExcludeFiles = @('secrets.json', '*.pyc', '*.pyo', '*.log')

if ($DryRun) {
    Write-Host "[DryRun] Would copy portable files to $To (excluding: $($ExcludeDirs -join ', '), secrets.json)" -ForegroundColor Yellow
    exit 0
}

New-Item -ItemType Directory -Path $To -Force | Out-Null
$RobocopyArgs = @($Root, $To, '/MIR', '/FFT', '/R:2', '/W:2', '/NP', '/XD') + $ExcludeDirs + @('/XF') + $ExcludeFiles
& robocopy @RobocopyArgs | Out-Null
$rc = $LASTEXITCODE
if ($rc -ge 8) {
    throw "robocopy failed with exit code $rc"
}

Write-Host "Backup complete! On your new machine, run: $To\scripts\rebuild.ps1" -ForegroundColor Cyan
