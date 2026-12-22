<#
.SYNOPSIS
  Set up SnapText in the current self-contained folder.
  Uses ./wheelhouse if present (offline), otherwise downloads via uv.lock.
#>
param(
    [switch]$Offline,
    [switch]$SkipModels,
    [switch]$WithMath
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

Write-Host "=== SnapText Setup ($Root) ===" -ForegroundColor Cyan

# 1. Ensure uv is available
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) {
    if ($Offline) {
        throw "uv is required for offline setup. Install uv on the machine or add it to PATH."
    }
    Write-Host "Installing uv via winget..." -ForegroundColor Yellow
    winget install --id=astral-sh.uv -e --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path','User')
}

# 2. Sync .venv from uv.lock (offline wheelhouse if present or -Offline)
$Wheelhouse = Join-Path $Root 'wheelhouse'
$UseWheelhouse = $Offline -or ((Test-Path $Wheelhouse -PathType Container) -and (Get-ChildItem $Wheelhouse -Filter '*.whl' -ErrorAction SilentlyContinue).Count -gt 0)

if ($UseWheelhouse) {
    Write-Host "Creating .venv from uv.lock using offline wheelhouse..." -ForegroundColor Green
    uv sync --python 3.12 --locked --offline --find-links $Wheelhouse --extra dev --extra bench
} else {
    Write-Host "Creating .venv from uv.lock..." -ForegroundColor Green
    uv sync --python 3.12 --locked --extra dev --extra bench
}

$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { throw "Virtualenv python not found at $Py" }

# 3. Verify or download models
if (-not $SkipModels) {
    $env:PYTHONIOENCODING = 'utf-8'
    if ($Offline -or $UseWheelhouse) {
        Write-Host "Verifying existing model checksums..." -ForegroundColor Green
        & $Py -m snaptext verify-models
    } else {
        Write-Host "Downloading and verifying required models..." -ForegroundColor Green
        & $Py -m snaptext download-models
        if ($WithMath) {
            & $Py -m snaptext download-models math_latex_onnx
        }
    }
}

# 4. Run doctor & self-test
& (Join-Path $PSScriptRoot 'doctor.ps1')
Write-Host "Running unit tests..." -ForegroundColor Green
& (Join-Path $Root '.venv\Scripts\pytest.exe') -q
Write-Host "SnapText setup complete! Launch with: .\.venv\Scripts\snaptext.exe" -ForegroundColor Cyan
