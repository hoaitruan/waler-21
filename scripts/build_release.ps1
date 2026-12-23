<#
.SYNOPSIS
  Package waler.21 as a self-contained portable .zip release bundle (with 6.26 MB FP16 ONNX models).
#>
param(
    [string]$OutDir = "dist"
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

$Version = "0.3.2"
$StageRoot = Join-Path $Root "$OutDir\waler.21-v$Version-portable"
$ZipPath = Join-Path $Root "$OutDir\waler.21-v$Version-win64-portable.zip"

if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
New-Item -ItemType Directory -Path $StageRoot -Force | Out-Null

Write-Host "=== Packaging waler.21 v$Version Portable Release ===" -ForegroundColor Cyan

# Copy source, scripts, manifest, lockfile, docs, LICENSE, README
foreach ($item in @('src', 'scripts', 'docs', 'pyproject.toml', 'uv.lock', 'README.md', 'LICENSE', 'waler.21.ps1')) {
    if (Test-Path $item) {
        Copy-Item $item -Destination (Join-Path $StageRoot $item) -Recurse -Force
    }
}

# Remove __pycache__ from staged src
Get-ChildItem $StageRoot -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

# Bundle only the ultra-compact 6.26 MB FP16 default models + vi_dict + manifest
New-Item -ItemType Directory -Path (Join-Path $StageRoot 'models\det') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $StageRoot 'models\ppocr_vi') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $StageRoot 'data') -Force | Out-Null
New-Item -ItemType File -Path (Join-Path $StageRoot 'data\.gitkeep') -Force | Out-Null

Copy-Item 'models\manifest.json' -Destination (Join-Path $StageRoot 'models\manifest.json') -Force
foreach ($rel in @('det\ppocrv5_det_fp16.onnx', 'ppocr_vi\ppocrv5_vi_rec_fp16.onnx', 'ppocr_vi\vi_dict.txt')) {
    $srcFile = Join-Path $Root "models\$rel"
    if (Test-Path $srcFile) {
        Copy-Item $srcFile -Destination (Join-Path $StageRoot "models\$rel") -Force
    }
}

# Add one-click Windows launcher (.cmd)
$Launcher = @"
@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
)
start "" "%~dp0.venv\Scripts\pythonw.exe" -m waler21
"@
Set-Content -Path (Join-Path $StageRoot 'waler.21.cmd') -Value $Launcher -Encoding ASCII

[System.IO.Compression.ZipFile]::CreateFromDirectory($StageRoot, $ZipPath, [System.IO.Compression.CompressionLevel]::Optimal, $false)
Remove-Item $StageRoot -Recurse -Force
$SizeMB = [math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host "Created portable bundle: $ZipPath ($SizeMB MB)" -ForegroundColor Green
