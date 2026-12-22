<#
.SYNOPSIS
  Diagnose Python, uv, virtualenv, ONNX Runtime, model SHA-256s, hotkeys, and WinRT OCR packs.
#>
$ErrorActionPreference = 'Continue'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$env:PYTHONIOENCODING = 'utf-8'

Write-Host "=== waler.21 Doctor ($Root) ===" -ForegroundColor Cyan

# 1. Python 3.12
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pyCmd) {
    Write-Host "[OK] Python: $(& python --version 2>&1)" -ForegroundColor Green
} else {
    Write-Host "[FAIL] Python not found. Fix: winget install Python.Python.3.12" -ForegroundColor Red
}

# 2. uv
$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCmd) {
    Write-Host "[OK] uv: $(& uv --version 2>&1)" -ForegroundColor Green
} else {
    Write-Host "[WARN] uv not found. Fix: winget install astral-sh.uv" -ForegroundColor Yellow
}

# 3. .venv & packages
$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (Test-Path $VenvPy) {
    Write-Host "[OK] .venv exists" -ForegroundColor Green
    & $VenvPy -m waler21 verify-models
    & $VenvPy -m waler21 status
    Write-Host "Checking ONNX Runtime providers..." -ForegroundColor Cyan
    & $VenvPy -c "import onnxruntime as ort; print('  ORT providers:', ort.get_available_providers())"
    Write-Host "Checking hotkey availability..." -ForegroundColor Cyan
    & $VenvPy -c "from waler21.config import ConfigManager; from waler21.ui.hotkey import check_hotkey_available; cfg=ConfigManager().load(); print('  Primary:', cfg.hotkey, '->', check_hotkey_available(cfg.hotkey)); print('  Image  :', cfg.image_hotkey, '->', check_hotkey_available(cfg.image_hotkey)); print('  Fallback:', cfg.fallback_hotkey, '->', check_hotkey_available(cfg.fallback_hotkey))"
} else {
    Write-Host "[FAIL] .venv missing. Fix: .\scripts\setup.ps1" -ForegroundColor Red
}
