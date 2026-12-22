<#
.SYNOPSIS
  Set up waler.21 in the current self-contained folder (zero Qt bloat, 6.26 MB FP16 ONNX models).
#>
param(
    [switch]$Offline,
    [switch]$SkipModels,
    [switch]$WithMath,
    [switch]$NoPrintScreenTakeover,
    [switch]$Dev
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

Write-Host "=== waler.21 Setup ($Root) ===" -ForegroundColor Cyan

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

# 2. Sync .venv from uv.lock
$Wheelhouse = Join-Path $Root 'wheelhouse'
$UseWheelhouse = $Offline -or ((Test-Path $Wheelhouse -PathType Container) -and (Get-ChildItem $Wheelhouse -Filter '*.whl' -ErrorAction SilentlyContinue).Count -gt 0)
$ExtraArgs = if ($Dev) { @('--extra', 'dev', '--extra', 'bench') } else { @('--no-dev') }

if ($UseWheelhouse) {
    Write-Host "Creating .venv from uv.lock using offline wheelhouse..." -ForegroundColor Green
    uv sync --python 3.12 --locked --offline --find-links $Wheelhouse @ExtraArgs
} else {
    Write-Host "Creating .venv from uv.lock (lean zero-Qt runtime profile)..." -ForegroundColor Green
    uv sync --python 3.12 --locked @ExtraArgs
}

$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { throw "Virtualenv python not found at $Py" }

# 3. Verify or download models (6.26 MB FP16 default bundle)
if (-not $SkipModels) {
    $env:PYTHONIOENCODING = 'utf-8'
    if ($Offline -or $UseWheelhouse) {
        Write-Host "Verifying existing model checksums..." -ForegroundColor Green
        & $Py -m waler21 verify-models
    } else {
        Write-Host "Downloading and verifying required FP16 models (6.26 MB)..." -ForegroundColor Green
        & $Py -m waler21 download-models
        if ($WithMath) {
            & $Py -m waler21 download-models math_latex_onnx
        }
    }
}

# 4. Take over PrintScreen from Windows 11 Snipping Tool unless opted out
if (-not $NoPrintScreenTakeover) {
    & $Py -m waler21 takeover-printscreen
}

# 5. Run doctor & optional unit tests
& (Join-Path $PSScriptRoot 'doctor.ps1')
$PytestExe = Join-Path $Root '.venv\Scripts\pytest.exe'
if (Test-Path $PytestExe) {
    Write-Host "Running unit tests..." -ForegroundColor Green
    & $PytestExe -q
}
Write-Host "waler.21 setup complete! Launch with: .\waler.21.cmd  (or .\.venv\Scripts\waler.21.exe)" -ForegroundColor Cyan
